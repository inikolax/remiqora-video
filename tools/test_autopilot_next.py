"""«Сделать ролик», stage 1 of the plan of 2026-12-31 (app/autopilot.py, flow.py, render.py, timings.py), without a GPU
or an LLM: a stop ends the job and waits in the project - after a restart too, a project of the older kind as well; the
times promised and taken; one scene that cannot be shot, an engine that goes down, a cancel; «Продолжить» by fact. The
engine is a stand-in at jobs.shoot (short ffmpeg clips), everything lives in a temp folder.

    .venv\\Scripts\\python.exe tools\\test_autopilot_next.py
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import app.main as main  # noqa: E402 - the routes, as the server has them
from app import autopilot as ap, clip_api, config, edit, flow, frames, hero, jobs, picture, places, projects, render, shotcheck, song, timings  # noqa: E402
from app.engine.comfy import EngineDown, EngineError  # noqa: E402
from app.llm import client as llm, writer  # noqa: E402
from app.planner import check  # noqa: E402
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_autopilot_next_"))
config.DATA_DIR = tmp
config.COMFY_INPUT, config.COMFY_OUTPUT = tmp / "in", tmp / "out"
projects.ROOT = tmp / "projects"
for d in (projects.ROOT, config.COMFY_INPUT, config.COMFY_OUTPUT):
    d.mkdir()
timings.FILE, timings.SHOOTS_FILE, timings.WRITER_FILE = tmp / "timings.json", tmp / "shoot_timings.json", tmp / "writer.json"

MODEL = SimpleNamespace(id="stand-in.gguf", name="stand-in", mmproj="mm.gguf")
QUEUED: list = []   # what the routes put into the queue: {kind, params, work}


def submit(kind, params, work, estimate=None, **kw):
    QUEUED.append({"kind": kind, "params": params, "work": work, "estimate": estimate})
    return jobs.Job(id=f"q{len(QUEUED)}", params=params, kind=kind, status="done", steps=0)


llm.find = lambda mid=None: MODEL
jobs.submit_task = submit
ap.COMFY.problems = lambda: []
ap.videomodels.weights_missing = lambda c: []
picture.problem = picture.edit_problem = lambda *a: None
cl = AsgiClient(main.app)


# ---------- projects and jobs ----------
def project(n: int = 4, kinds: str = "", clip: bool = False, **auto) -> str:
    """A written story (or a clip) of `n` short scenes; `kinds`: "c" for a continuation."""
    p = projects.create({"idea": "x", "seconds": 5 * n, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft",
                         "output": {"size": "off"}})
    plan = writer.new_plan("ночной город", 5 * n, "one", "", "", None, seed=1)
    base = plan["scenes"][0]
    plan["scenes"] = [{**base, "index": i, "id": f"s{i}", "kind": "continue" if kinds[i:i + 1] == "c" else "new", "seed": 100 + i, "seconds": 1.0,
                       "ru": "Она идёт.", "beats_en": [f"She walks toward the camera slowly, take {i}."], "place_en": "A night street."} for i in range(n)]
    plan["cast"] = [{"gender": "female", "age": 25, "en": "a 25-year-old woman", "outfit_en": "a coat", "ru": "", "outfit_ru": ""}]
    if clip:
        plan["clip"] = {"song": "none", "name": "Песня", "from": 0, "to": n}
    p["plan"] = check.plan(plan)
    if auto:
        p["autopilot"] = {"req": ap.Autopilot(idea="ночной город", what="story", video_model="h3", stops="key", quality="draft").model_dump(), "done": ["write"], **auto}
    projects.save(p)
    return p["id"]


def job_of(pid, kind="render") -> jobs.Job:
    j = jobs.Job(id=f"j{time.time_ns()}", params={"project": pid}, kind=kind, status="running", steps=0)
    j.started = time.time()
    return j


def go(coro):
    return asyncio.run(coro)


# ---------- the engine ----------
class Engine:
    """jobs.shoot's stand-in: `plan[n]` - the error of the n-th call (1-based) or None; the clip is a coloured second."""

    def __init__(self):
        self.calls, self.errors, self.bad = 0, {}, set()

    async def __call__(self, job, prompt, w, h, length, seed, loras, first, prefix, *a, **kw):
        self.calls += 1
        e = self.errors.get(self.calls)
        if e is None and any(f"take {i}." in prompt for i in self.bad):
            e = EngineError("stand-in: the scene cannot be shot")
        if e:
            raise e
        name = f"{self.calls}_{seed}"
        mp4, png = config.COMFY_OUTPUT / f"{name}.mp4", config.COMFY_OUTPUT / f"{name}.png"
        hue = f"0x{(seed * 7919) % 0xffffff:06x}"
        subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color={hue}:s={w}x{h}:r=24", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                        "-frames:v", str(length), "-shortest", "-c:v", "libx264", "-preset", "ultrafast", str(mp4)], check=True)
        subprocess.run([config.FFMPEG, "-y", "-v", "error", "-i", str(mp4), "-frames:v", "1", str(png)], check=True)
        return str(mp4), str(png)


ENGINE = Engine()
REAL_SHOOT = jobs.shoot


def fresh() -> Engine:
    global ENGINE
    ENGINE = Engine()
    jobs.shoot = ENGINE
    return ENGINE


async def no_problems(mp4, judge):
    return []


async def nothing(*a, **k):
    return []


shotcheck.problems = no_problems
jobs.encode_ahead = nothing


# ---------- 1. the stops ----------
def hero_stop() -> None:
    print("«Выберите героя»: the job ends, the project waits")
    n = {"i": 0}

    async def tries(job, pid, i, photo, every):
        cur, new = projects.load(pid), []
        for _ in range(ap.TRIES if every else 1):
            n["i"] += 1
            f = f"cast_t{n['i']}.png"
            (projects.folder(pid) / f).write_bytes(b"png")
            new.append({"file": f, "seed": n["i"], "faces": 1})
        cur["plan"]["cast"][i].setdefault("tries", []).extend(new)
        projects.save(cur)
        return new
    real, ap._tries = ap._tries, tries
    calls: list = []

    def stage(nm):
        async def f(job, pid, *a, **k):
            calls.append(nm)
        return f
    keep = clip_api.group_places, clip_api.draw_places, clip_api.draw_frames
    clip_api.group_places, clip_api.draw_places, clip_api.draw_frames = stage("group"), stage("places"), stage("frames")
    try:
        pid = project(stage="hero", stopped=True)
        req = ap.Autopilot(**projects.load(pid)["autopilot"]["req"])
        job = job_of(pid, "autopilot")
        r = go(ap.run(job, req, pid))
        a = projects.load(pid)["autopilot"]
        ok(r == {"project": pid, "complete": False, "paused": "hero"} and job.progress["stage"] == "paused", "the job ends: nothing holds the queue")
        ok(a["paused"] and a["stage"] == "hero" and a["ask"]["kind"] == "hero" and len(a["ask"]["tries"]) == 3 and "until" not in a["ask"], "the question is in the project, with no deadline")
        f = cl.get(f"/api/projects/{pid}/flow").json()
        ok(f["wait"] == "cast" and f["paused"] and f["ask"]["best"] == "cast_t1.png", "the ribbon: «Состав» waits, with the tries")
        ok(projects.summary(projects.load(pid))["auto"]["paused"] is True, "the card: paused")
        post = lambda body: cl.post(f"/api/projects/{pid}/autopilot/answer", body)  # noqa: E731
        ok(post({}).status_code == 400 and post({"pick": "cast_no.png"}).status_code == 400, "no answer, a try that is not among them: 400")
        QUEUED.clear()
        ok(post({"more": True}).status_code == 200 and QUEUED[0]["kind"] == "autopilot", "«Другие»: a new job")
        go(QUEUED[0]["work"](job_of(pid, "autopilot")))
        a = projects.load(pid)["autopilot"]
        ok(a["ask"]["tries"][0]["file"] == "cast_t4.png" and a["paused"], "... three new tries, asked again")
        ok(post({"pick": "cast_t5.png"}).status_code == 200 and projects.load(pid)["plan"]["cast"][0]["photo"] == "cast_t5.png", "the picked try is the portrait at once")
        ok(post({"pick": "cast_t5.png"}).status_code == 409, "answered: nothing is asked any more (409)")
        r = go(QUEUED[1]["work"](job_of(pid, "autopilot")))
        ok(calls == ["group", "places", "frames"] and r["paused"] == "storyboard" and n["i"] == 6, f"... on to the storyboard, no new tries ({calls})")

        print("«Раскадровка»: before anything is shot")
        a = projects.load(pid)["autopilot"]
        f = cl.get(f"/api/projects/{pid}/flow").json()
        ok(a["paused"] and a["stage"] == "storyboard" and not a.get("ask") and a["done"][-1] == "frames", "paused at the stage named storyboard")
        ok(f["wait"] == "shoot" and f["stage"] == "storyboard", "the ribbon: «Съёмка» waits")
        ok(projects.load(pid)["settings"]["output"]["size"] == "1080p" and a["quality_set"], "the quality asked is in the project already")
        ok(cl.get(f"/api/projects/{pid}/storyboard").json()["waits"], "the storyboard's page knows the stop: its «Снимать» is «Продолжить»")
        ok(cl.put(f"/api/projects/{pid}/storyboard/shooting", {"quality": "final", "budget": 2}).status_code == 200, "... its quality and spare retakes")
        shot = []

        async def render_(job, req, pid):
            ap._final(pid, req.quality)
            shot.append((projects.load(pid)["settings"]["quality"], shotcheck.retake_budget(projects.load(pid)["settings"])))
            return {"complete": True}
        real_render, ap._render = ap._render, render_
        QUEUED.clear()
        ok(cl.post(f"/api/projects/{pid}/autopilot").status_code == 200, "the page's «Снимать» (POST /autopilot) starts the shooting")
        r = go(QUEUED[0]["work"](job_of(pid, "autopilot")))
        ap._render = real_render
        ok(r["complete"] and shot == [("final", 2)], f"... with what was chosen on the page ({shot})")
        ok(not cl.get(f"/api/projects/{pid}/storyboard").json()["waits"], "... and the stop is over")

        print("the look changed at the storyboard")
        pid = project(stage="storyboard", paused=True, stopped=True, hero_ok=True)
        p = projects.load(pid)
        p["autopilot"]["done"] = ["write", "hero", "places", "frames"]
        projects.save(p)
        QUEUED.clear()
        same = cl.post(f"/api/projects/{pid}/autopilot/answer", {"look": ap.story.look_now(p)["look"]})
        ok(same.status_code == 200 and not QUEUED and projects.load(pid)["autopilot"]["paused"], "the same look: nothing starts, the stop stays")
        calls.clear()
        ok(cl.post(f"/api/projects/{pid}/autopilot/answer", {"look": "anime"}).status_code == 200 and projects.load(pid)["plan"]["look"] == "anime", "another look: saved")
        r = go(QUEUED[0]["work"](job_of(pid, "autopilot")))
        ok(calls == ["frames"] and r["paused"] == "storyboard", f"... the frames drawn in it, the storyboard shown again ({calls})")
    finally:
        ap._tries = real
        clip_api.group_places, clip_api.draw_places, clip_api.draw_frames = keep


def older() -> None:
    print("a project of the older kind")
    pid = project(stage="trial", stopped=False, ask={"kind": "trial", "scene": 1, "file": "scenes/k.mp4", "until": 1})
    before = (projects.folder(pid) / "project.json").read_bytes()
    f = cl.get(f"/api/projects/{pid}/flow").json()
    ok(f["wait"] == "shoot" and f["stage"] == "storyboard" and f["trial"] == {"scene": 1, "file": "scenes/k.mp4"}, "a restart in the trial's minute: the storyboard waits, the trial is there")
    cl.get(f"/api/projects/{pid}")
    cl.get(f"/api/projects/{pid}/autopilot/left")
    ok((projects.folder(pid) / "project.json").read_bytes() == before, "opening it changes nothing in the file")
    pid = project(stage="hero", ask={"kind": "hero", "tries": [{"file": "cast_a.png"}], "best": "cast_a.png", "until": 1})
    ok(cl.get(f"/api/projects/{pid}/flow").json()["wait"] == "cast", "a restart in the hero's minute: the pick waits")
    st = ap.standing({"stage": "render", "done": ["write", "hero", "places", "frames", "trial"], "error": "x"})
    ok("storyboard" in st["done"], "failed in the shooting after its trial: no storyboard stop on the way")
    st = ap.standing({"stage": "trial", "paused": True, "done": ["write", "frames"]})
    ok(st["stage"] == "storyboard" and "storyboard" not in st["done"], "«на каждом шаге» paused before the trial: the storyboard's stop")
    fin = {"finished": True, "done": ["write", "trial", "render"], "stage": None}
    ok(ap.standing(fin) == fin and ap.standing(None) == {}, "a finished one, none at all: as they are")
    beat = {"req": {"what": "beat"}, "stage": "render", "done": []}
    ok(ap.standing(beat) == beat, "a beat clip: untouched")


def trial_button() -> None:
    print("«Пробная сцена» is a button")
    fresh()
    pid = project(3, stage="storyboard", paused=True, stopped=True)
    QUEUED.clear()
    r = cl.post(f"/api/projects/{pid}/autopilot/trial", {"scene": 1})
    ok(r.status_code == 200 and QUEUED[0]["kind"] == "take", "a job of its own")
    go(QUEUED[0]["work"](job_of(pid, "take")))
    p = projects.load(pid)
    ok(p["autopilot"]["trial"]["scene"] == 1 and (projects.folder(pid) / p["autopilot"]["trial"]["file"]).exists() and p["autopilot"]["paused"], "the shot is kept, the stop stays")
    ok(render.preview(p)["scenes"] == ["shoot", "cached", "shoot"], "... and the shooting takes it from the cache")
    ok(cl.post(f"/api/projects/{pid}/autopilot/trial", {"scene": 9}).status_code == 404 and cl.post(f"/api/projects/{pid}/autopilot/trial", {"scene": -1}).status_code == 422, "no such scene: refused")


# ---------- 2. the time ----------
def times() -> None:
    print("the spare for retakes, measured")
    for f in (timings.SHOOTS_FILE, timings.FILE):
        f.unlink(missing_ok=True)
    g, n = timings.spare("h3")
    ok(abs(g - timings.RETAKES_GUESS) < 1e-6 and n == 0, "nothing measured: the guess")
    ok(timings.spare("h3", 0)[0] == 0 and timings.spare("h3", 2)[0] > g and timings.spare("h3", 1, faces=True)[0] > g, "no retakes: no spare; two, and the face rounds: more")
    timings.record_shoot("h3", 100, 10000, 3000, 1)
    m, n = timings.spare("h3")
    ok(0.27 < m < 0.3 and n == 100, f"a hundred scenes with 30 %: nearly that ({m})")
    ok(timings.spare("ltx25")[1] == 0, "another model: its own")
    ok(abs(timings.spare("h3", 2)[0] - m * 1.5) < 0.001, "two retakes at most: half as much again")
    for i in range(timings.KEEP + 30):
        timings.record("final", 1280, 704, 121, 0, 100, False)
    for i in range(3):
        timings.record("ltx25:final", 1280, 704, 121, 0, 100, False)
    timings.record("final", 1280, 704, 121, 0, 100, False)
    import json
    rows = json.loads(timings.FILE.read_text(encoding="utf-8"))
    ok(sum(r["q"] == "final" for r in rows) == timings.KEEP and sum(r["q"] != "final" for r in rows) == 3, "a long night of one model keeps the other's few records")
    ok([shotcheck.retake_budget({"retake_budget": x}) for x in (0, 1, 2, 9, -3, "x", None)] == [0, 1, 2, 2, 0, 1, 1] and shotcheck.retake_budget({}) == 1, "the project's budget: 0..2, one by default")
    pid = project(2)
    pre = render.preview(projects.load(pid))
    ok(pre["spare"] > 0 and isinstance(pre["rough"], bool), f"the shooting's estimate says its spare ({pre['seconds']} + {pre['spare']})")
    p = cl.put(f"/api/projects/{pid}", {"settings": {"retake_budget": 7}})
    ok(p.status_code == 200 and projects.load(pid)["settings"]["retake_budget"] == 2, "PUT /api/projects keeps it, in its limits")
    timings.SHOOTS_FILE.unlink()

    print("promised and taken")
    fresh()
    pid = project(2, stage="storyboard", paused=True, stopped=True, hero_ok=True)
    p = projects.load(pid)
    p["autopilot"]["done"] = ["write", "hero", "places", "frames"]
    p["autopilot"]["times"] = {"write": {"promised": 40, "actual": 50}}
    for s in p["plan"]["scenes"]:
        s["start_photo"] = "own.png"
    projects.save(p)
    from PIL import Image
    Image.new("RGB", (1280, 704), "gray").save(projects.folder(pid) / "own.png")
    QUEUED.clear()
    cl.post(f"/api/projects/{pid}/autopilot")
    r = go(QUEUED[0]["work"](job_of(pid, "autopilot")))
    a = projects.load(pid)["autopilot"]
    ok(r["complete"] and a["finished"] and a["times"]["write"] == {"promised": 40, "actual": 50}, "a stage done keeps its figures")
    ok(a["times"]["render"]["promised"] > 60 and a["times"]["render"]["actual"] >= 1, f"the shooting: {a['times']['render']}")
    f = cl.get(f"/api/projects/{pid}/flow").json()
    ok(f["times"] == {"promised": 40 + a["times"]["render"]["promised"], "actual": 50 + a["times"]["render"]["actual"]}, f"the video's screen: {f['times']}")
    ok(timings.spare("h3")[1] == 2, "the shoot went into the measured ones")


# ---------- 3. a scene that cannot be shot ----------
def run_render(pid, **kw):
    j = job_of(pid)
    return j, go(render.run(j, pid, **kw))


def one_scene() -> None:
    print("one scene that cannot be shot")
    e = fresh()
    e.bad = {1}
    pid = project(5, kinds="nncnn")
    j, r = run_render(pid)
    ok(not r["complete"] and [x["index"] for x in r["failed"]] == [1, 2] and "сцену 2" in r["failed"][1]["why"], f"the scene and the one going on from it: {[x['index'] + 1 for x in r['failed']]}")
    ok(r["failed"][0]["why"] == "stand-in: the scene cannot be shot" and [x["index"] for x in r["shots"]] == [0, 3, 4], "... with the reason; the others are shot")
    ok(r.get("video") and (projects.folder(pid) / r["video"]).exists() and abs(r["duration"] - sum(render.scene_length(projects.load(pid)["settings"], 1.0) / 24 for _ in range(3))) < 0.3, f"the video goes without them ({r.get('duration')} s)")
    ok(not (projects.load(pid).get("edit") or {}).get("off"), "the user's montage is not changed")
    ok([x["status"] for x in j.progress["scenes"]] == ["done", "failed", "failed", "done", "done"], "the rows say it")
    f = flow.state(projects.load(pid))
    st = {x["id"]: x for x in f["steps"]}
    ok([x["index"] for x in st["shoot"]["failed"]] == [1, 2] and st["edit"]["built"] and st["edit"]["state"] == "done", "the ribbon: which and why; the video is built without them, not old")
    e.bad = set()
    n = e.calls
    j, r = run_render(pid)
    ok(r["complete"] and "failed" not in r and e.calls == n + 2, "«Переснять эти»: only those two are shot, the video is whole")

    print("a clip keeps its time")
    e = fresh()
    e.bad = {1}
    pid = project(4, clip=True)
    j, r = run_render(pid)
    ok([x["index"] for x in r["failed"]] == [1] and abs(r["duration"] - 4) < 0.1, f"a still stands in the scene's place: {r['duration']} s of 4")
    ok(list((projects.folder(pid) / "scenes").glob("gap_*.mp4")) != [], "... a file of its own, no shot's key taken")

    print("the engine goes down")
    e = fresh()
    e.errors = {2: EngineDown("crash")}
    pid = project(3)
    j, r = run_render(pid)
    ok(r["complete"] and e.calls == 4 and any("ещё раз" in x for x in j.progress["notes"]), "once: the scene is shot again by itself, and said")
    e = fresh()
    e.errors = {2: EngineDown("crash"), 3: EngineDown("crash")}
    pid = project(3)
    try:
        run_render(pid)
        ok(False, "twice in a row: the run stops")
    except EngineError as x:
        ok("дважды" in str(x) and e.calls == 3, f"twice in a row: the run stops ({x})")
    ok(render.preview(projects.load(pid))["scenes"][0] == "cached", "... what was shot stays")
    e = fresh()
    down = EngineDown("crash")
    down.twice = True
    e.errors = {1: down}
    try:
        run_render(project(3))
        ok(False, "jobs.shoot had tried again already: stops at once")
    except EngineError:
        ok(e.calls == 1, "jobs.shoot had tried again already: stops at once")

    print("what is not one scene's failure")
    e = fresh()
    e.bad = {0, 1, 2, 3, 4}
    try:
        run_render(project(5))
        ok(False, "one reason for every scene: the job fails")
    except EngineError as x:
        ok(e.calls == render.SAME_FAILS, f"one reason three times in a row: the job fails, the rest are not tried ({x})")
    e = fresh()
    e.errors = {2: asyncio.CancelledError()}
    try:
        run_render(project(3))
        ok(False, "a cancel goes through")
    except asyncio.CancelledError:
        ok(e.calls == 2, "a cancel goes through")
    from app.engine.comfy import Interrupted
    e = fresh()
    e.errors = {2: Interrupted("stop")}
    try:
        run_render(project(3))
        ok(False, "an interrupt goes through")
    except Interrupted:
        ok(e.calls == 2, "an interrupt goes through")

    async def cancel_inside():
        """The engine answers a cancel with its own error, as a worker killed under a shot does."""
        async def shoot(*a, **k):
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError as x:
                raise EngineDown("killed") from x
        jobs.shoot = shoot
        pid = project(3)
        t = asyncio.ensure_future(render.run(job_of(pid), pid))
        await asyncio.sleep(0.5)
        t.cancel()
        try:
            await t
            return False
        except (EngineError, asyncio.CancelledError):
            return True
    ok(go(cancel_inside()), "an error on the way out of a cancel is not tried again")

    print("a retake that cannot be shot")
    e = fresh()
    e.errors = {2: EngineError("no")}
    pid = project(2)

    async def bad_once(mp4, judge):
        return [shotcheck.checks.Problem("black", 0, 1.0, 1.0)] if not bad_once.seen and not setattr(bad_once, "seen", True) else []
    bad_once.seen = False
    shotcheck.problems = bad_once
    try:
        j, r = run_render(pid)
    finally:
        shotcheck.problems = no_problems
    ok(r["complete"] and e.calls == 3, f"the first take goes into the video ({j.progress.get('notes')}, {r.get('failed')}, {e.calls})")

    print("«Сделать ролик» with a scene not shot")
    e = fresh()
    e.bad = {1}
    pid = project(3, stage="render", stopped=True, hero_ok=True)
    p = projects.load(pid)
    p["autopilot"]["done"] = ["write", "hero", "places", "frames", "storyboard"]
    projects.save(p)
    keep, ap._again = ap._again, lambda pid, done, redo: done
    r = go(ap.run(job_of(pid, "autopilot"), ap.Autopilot(**p["autopilot"]["req"]), pid))
    ap._again = keep
    a = projects.load(pid)["autopilot"]
    ok(a["finished"] and not a.get("error") and not r["complete"] and [x["index"] for x in r["failed"]] == [1], "the autopilot ends with the video, not with an error")


# ---------- 4. «Продолжить» by fact ----------
def by_fact() -> None:
    print("«Продолжить» by fact")
    fresh()
    pid = project(4)
    p = projects.load(pid)
    p["autopilot"] = {"req": ap.Autopilot(idea="ночной город", what="story", video_model="h3", stops="key", quality="draft").model_dump(), "hero_ok": True,
                      "done": ["write", "hero", "places", "frames", "storyboard"], "stage": "render", "stopped": True, "quality_set": True}
    from PIL import Image
    folder = projects.folder(pid)
    p["plan"]["places"] = [{"id": "aa", "name_ru": "Пляж", "en": "a beach", "photo": "place_aa_1.png", "drawn": True},
                           {"id": "bb", "name_ru": "Лес", "en": "a forest", "photo": "place_bb_1.png", "drawn": True}]
    p["plan"]["cast"][0].update(photo="cast_a.png", drawn=True)
    for i, s in enumerate(p["plan"]["scenes"]):
        s.update(place="aa" if i < 2 else "bb", start_photo=f"frame_s{i}_1.png", frame={"seed": 1, "ok": True, "place": "place_aa_1.png" if i < 2 else "place_bb_1.png"})
        Image.new("RGB", (1280, 704), (40 * i, 80, 90)).save(folder / f"frame_s{i}_1.png")
    for f in ("place_aa_1.png", "place_bb_1.png", "cast_a.png"):
        Image.new("RGB", (640, 352), "gray").save(folder / f)
    p["plan"] = check.plan(p["plan"])
    projects.save(p)
    keep = hero.portrait_faces
    hero.portrait_faces = lambda img: []
    try:
        lf = cl.get(f"/api/projects/{pid}/autopilot/left").json()
        ok(lf["places"] == [] and lf["frames"] == [] and len(lf["shoot"]) == 4 and not lf["again"], "nothing old: only the shooting is left")
        run_render(pid)
        lf = flow.left(projects.load(pid))
        ok(lf["shoot"] == [] and not lf["montage"] and lf["seconds"] == 0, f"all shot and built: nothing left ({lf['seconds']} s)")
        p = projects.load(pid)
        p["plan"]["places"][0]["stale"] = True
        p["plan"]["scenes"][3]["beats_en"] = ["She stops and looks back, take 3."]
        p["plan"] = check.plan(p["plan"])
        p["autopilot"].update(finished=True, stage=None, done=["write", "hero", "places", "frames", "storyboard", "render"])
        projects.save(p)
        lf = cl.get(f"/api/projects/{pid}/autopilot/left").json()
        ok(lf["places"] == ["aa"] and lf["frames"] == [0, 1] and lf["reshoot"] == [0, 1, 3] and lf["again"], f"a place's words and a scene's words changed: {lf['places']}, {lf['frames']}, {lf['reshoot']}")
        ok(lf["seconds"] > lf["spare"] > 0, f"... and its time ({lf['seconds']} s)")
        # «Оставить» on the storyboard: the user took the old frame as it is
        ok(cl.put(f"/api/projects/{pid}/storyboard/mark", {"scene": "s0", "mark": "keep"}).status_code == 200, "a mark «Оставить» on an old frame")
        lf = flow.left(projects.load(pid))
        ok(lf["frames"] == [1] and lf["reshoot"] == [1, 3], f"... is not redrawn or reshot ({lf['frames']}, {lf['reshoot']})")
        cl.put(f"/api/projects/{pid}/storyboard/mark", {"scene": "s0", "mark": None})
        did: list = []

        async def draw(job, pid, ids=None, seed=None):
            did.append(("places", ids))
            cur = projects.load(pid)
            for x in cur["plan"]["places"]:
                if x["id"] in ids:
                    Image.new("RGB", (640, 352), "blue").save(folder / "place_aa_2.png")
                    x.update(photo="place_aa_2.png")
                    x.pop("stale", None)
            projects.save(cur)

        async def many(job, pid, indices=None, seed=None, better=False, auto=False):
            did.append(("frames", indices))
            cur = projects.load(pid)
            for i in indices:
                f = f"frame_s{i}_2.png"
                Image.new("RGB", (1280, 704), (200, 10 * i, 9)).save(folder / f)
                cur["plan"]["scenes"][i].update(start_photo=f, frame={"seed": 2, "ok": True, "place": "place_aa_2.png"})
            projects.save(cur)
        real = places.draw, frames.draw_many
        places.draw, frames.draw_many = draw, many
        e = fresh()
        try:
            QUEUED.clear()
            ok(cl.post(f"/api/projects/{pid}/autopilot").status_code == 200, "«Продолжить» on the finished video")
            r = go(QUEUED[0]["work"](job_of(pid, "autopilot")))
        finally:
            places.draw, frames.draw_many = real
        ok(did == [("places", ["aa"]), ("frames", [0, 1])], f"only what is old is drawn ({did})")
        ok(r["complete"] and e.calls == 3, f"... and three scenes shot, no stop on the way ({e.calls})")
        lf = flow.left(projects.load(pid))
        ok(not lf["again"] and not lf["shoot"], "nothing old after it")
        # the note of a stage that could not: said on its step, until the picture is there
        p = projects.load(pid)
        p["autopilot"]["notes"] = {"frames_error": "no model"}
        ok(flow.state(p)["notes"] == {}, "every frame is there: the old note is quiet")
        p["plan"]["scenes"][0].pop("start_photo")
        ok(flow.state(p)["notes"] == {"frames": "no model"} and flow.left(p)["frames"] == [0], "a frame missing: said on «Кадры», and drawn by «Продолжить»")
        p["autopilot"]["notes"] = {}
        ok(flow.left(p)["frames"] == [], "a frame the user took off: not drawn again")
    finally:
        hero.portrait_faces = keep


if __name__ == "__main__":
    try:
        hero_stop()
        older()
        trial_button()
        times()
        one_scene()
        by_fact()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
