"""The home's one path (stage 1 of the creation flow): one request for «Сделать ролик» with every home setting, and
«Останавливаться и спрашивать меня» (`stops`: never | key | every) instead of «Пошагово» and «Спрашивать меня» -
the older `ask` mapped on it, the marks on the ribbon (stops_at), the six steps' table equal on the page and the
server, and whole runs with stand-ins for the writer and the GPU stages at all three levels (every: a pause after each
step, «Дальше» = «Продолжить»). No GPU, no LLM.

    .venv\\Scripts\\python.exe tools\\test_flow.py
"""
from __future__ import annotations

import asyncio
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import autopilot as ap, clip_api, jobs, picture, projects, story  # noqa: E402
from app.llm import client as llm  # noqa: E402
from app.planner import check  # noqa: E402
from pydantic import ValidationError  # noqa: E402

failed = 0
MODEL = SimpleNamespace(id="stand-in.gguf", name="stand-in", mmproj="mm.gguf")
IDEA = "Лето, море, подруги едут к закату"
LORAS = [{"id": "h3/film.safetensors", "name": "Film", "strength": 0.7}]
PICS = {"krea": [{"id": "krea/x.safetensors", "name": "X", "strength": 0.9}], "flux2": []}


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)
        self.saved.clear()


def levels() -> None:
    print("«Останавливаться и спрашивать меня»: the level and the older `ask`")
    A = ap.Autopilot
    ok(A(idea=IDEA).stops == "key" and A(idea=IDEA).ask is True, "nothing said: key (the page's default too), the stages read ask = true")
    ok(A(idea=IDEA, ask=True).stops == "key", "ask true -> key")
    ok(A(idea=IDEA, ask=False).stops == "never" and A(idea=IDEA, ask=False).ask is False, "ask false -> never")
    ok(A(idea=IDEA, stops="every").ask is True and A(idea=IDEA, stops="never", ask=True).stops == "never", "stops wins over ask")
    try:
        A(idea=IDEA, stops="sometimes")
        ok(False, "an unknown level: refused")
    except ValidationError:
        ok(True, "an unknown level: refused")
    d = A(idea=IDEA, stops="every").model_dump()
    ok(d["stops"] == "every" and A(**d).stops == "every", "the saved request («Продолжить» reads it) keeps the level")
    ok(A(**{**d, "stops": "", "ask": False}).stops == "never", "a request saved before `stops`: its ask")
    story_ = dict(idea=IDEA, video_model="h3")
    ok("storyboard" in ap.stages_of(A(**story_)) and "storyboard" in ap.stages_of(A(**story_, stops="every")), "key and every: the storyboard's stop")
    ok("storyboard" not in ap.stages_of(A(**story_, stops="never")), "never: no storyboard's stop")


def marks() -> None:
    print("the marks on the ribbon (stops_at)")
    A = ap.Autopilot
    s = dict(idea=IDEA, video_model="h3")
    ok(ap.stops_at(A(**s, stops="never")) == [], "never: no mark")
    ok(ap.stops_at(A(**s, stops="key")) == ["cast", "shoot"], "key: the hero's pick and the storyboard")
    ok(ap.stops_at(A(**s, stops="key", hero=False)) == ["shoot"], "key, no hero drawn: the storyboard only")
    ok(ap.stops_at(A(**s, stops="every")) == ["script", "cast", "places", "frames", "shoot"], "every: every step but the last")
    ok(ap.stops_at(A(**s, stops="every", frames=False)) == ["script", "cast", "shoot"], "every, frames off: no places / frames steps")
    ok(ap.stops_at(A(**s, stops="every", script="own")) == [], "every, «пишу сам»: one step, nothing to stop at")
    ok(ap.stops_at(A(what="beat", song="x", stops="every")) == [], "a beat clip: its own route, no marks")
    # the song's words and the script are one step; the storyboard's stop and the shooting too
    clip = A(song="abc", stops="every")
    st = ap.stages_of(clip)
    ok(st[:2] == ("words", "write") and ap.pause_before(clip, st, "words", []) is None, "a clip: no pause between the words and the script")
    ok(ap.pause_before(clip, st, "write", ["words", "write"]) == "hero", "... a pause after the script")
    ok(ap.pause_before(clip, st, "storyboard", []) is None and ap.pause_before(clip, st, "render", []) is None, "... none between the storyboard and the shooting, none after the last")


def table() -> None:
    print("the six steps: one table on the page and the server")
    src = (ROOT / "frontend" / "src" / "lib" / "flow.ts").read_text(encoding="utf-8")
    body = src[src.index("export const FLOW:"):]
    body = body[:body.index("]\n") if "]\n" in body else len(body)]
    page = [(m.group(1), tuple(re.findall(r"'(\w+)'", m.group(2)))) for m in re.finditer(r"\['(\w+)', \[([^\]]*)\]\]", body)]
    ok(tuple(page) == ap.FLOW, f"lib/flow.ts FLOW == app/autopilot.py FLOW ({[p[0] for p in page]})")
    ok(set(ap.FLOW_OF) == {*ap.STAGES, "trial"}, "every server stage falls on one step (and the older projects' trial scene)")


def request() -> None:
    print("one request: every home setting reaches the project")
    A = ap.Autopilot
    r = A(idea=IDEA, video_model="h3", seconds=45, mode="several", music="тихое пианино", loras=LORAS, pic_loras=PICS, quality="draft",
          hero=False, frames=True, places=False, stops="every", delivery="cinema", look="noir", hero_text="рыжая девушка в плаще")
    n = ap._story_req(r)
    ok((n.music, n.loras, n.pic_loras, n.hero_text, n.mode, n.seconds) == ("тихое пианино", LORAS, PICS, "рыжая девушка в плаще", "several", 45),
       "a story: music, LoRA, the pictures' LoRA, the hero in words, who, the length")
    c = ap._clip_req(A(song="abc", loras=LORAS, pic_loras=PICS), 0.0, 20.0)
    ok(c.loras == LORAS and c.pic_loras == PICS, "a clip: LoRA and the pictures' LoRA")
    ok(ap._clip_req(A(song="abc"), 0.0, 20.0).loras == [] and ap._story_req(A(idea=IDEA)).music == "", "nothing given: as before")
    # the API takes the same body the page sends
    from test_looks import AsgiClient
    cl = AsgiClient(main.app)
    base = {"idea": "Девушка на велосипеде едет вдоль моря на закате", "video_model": "h3", "seconds": 30}
    for lv, marks_ in (("never", []), ("key", ["cast", "shoot"]), ("every", ["script", "cast", "places", "frames", "shoot"])):
        d = cl.post("/api/autopilot/estimate", {**base, "stops": lv, "loras": LORAS, "pic_loras": PICS, "music": "пианино"}).json()
        ok(d.get("stops") == lv and d.get("stops_at") == marks_, f"the estimate, {lv}: its marks {d.get('stops_at')}")
    d = cl.post("/api/autopilot/estimate", base).json()
    ok(d["stops"] == "key" and "storyboard" in d["run"], "the estimate with no level: key, the storyboard in the route")
    ok(cl.post("/api/autopilot/estimate", {**base, "ask": False}).json()["stops"] == "never", "... ask false: never")
    ok(cl.post("/api/autopilot", {**base, "stops": "nope"}).status_code == 422, "an unknown level: 422")


def _runs(level: str, pt: Patch, calls: list) -> tuple[str, list[dict]]:
    """A whole story at this level with stand-ins; every «Дальше» pressed as soon as the job pauses. -> (the project,
    the results of the jobs)."""
    req = ap.Autopilot(idea=IDEA, video_model="h3", seconds=10, stops=level, music="скрипка", loras=LORAS, pic_loras=PICS, quality="draft")
    ap._check(req)
    outs, pid, n = [], None, 0
    while True:
        n += 1
        job = jobs.Job(id=f"tflow{level}{n}", params={"project": pid}, kind="autopilot", status="running", steps=0)
        job.started = time.time()
        if pid:   # «Дальше» / «Продолжить»: what resume() does - the saved request, checked again
            p = projects.load(pid)
            p["autopilot"] = ap.standing(p["autopilot"])
            ap._go_on(p, p["autopilot"], {})
            projects.save(p)
            saved = p["autopilot"]["req"]
            req = ap.Autopilot(**saved)
            ap._check(req)
        outs.append(asyncio.run(ap.run(job, req, pid)))
        pid = outs[-1]["project"]
        if outs[-1].get("complete") or n > 10:
            return pid, outs


def runs() -> None:
    print("whole runs with stand-ins, at each level")
    pt = Patch()
    calls: list = []

    async def write(pid, plan, mode):
        calls.append("write")
        for s in plan["scenes"]:
            s.update(ru="Она идёт.", beats_en=["She walks toward the camera slowly through the rain."], place_en="A night street.")
        plan["cast"] = [{"gender": "female", "age": 25, "en": "a woman", "outfit_en": "a coat", "ru": "", "outfit_ru": ""}]
        cur = projects.load(pid)
        cur["plan"] = check.plan(plan)
        return projects.save(cur)

    def stage(nm):
        async def f(job, *a, **k):
            calls.append(nm)
            return {"complete": True} if nm == "render" else None
        return f
    pt(llm, "find", lambda mid=None: MODEL)
    pt(story, "write", write)
    pt(ap, "_hero", stage("hero"))
    pt(clip_api, "group_places", stage("places"))
    pt(clip_api, "draw_places", stage("places_draw"))
    pt(clip_api, "draw_frames", stage("frames"))
    pt(ap, "_render", stage("render"))
    pt(picture, "edit_problem", lambda: None)
    pt(ap.COMFY, "problems", lambda: [])
    pt(ap.videomodels, "weights_missing", lambda c: [])
    made = []
    try:
        calls.clear()
        pid, outs = _runs("never", pt, calls)
        made.append(pid)
        ok(len(outs) == 1 and outs[0]["complete"] and calls == ["write", "hero", "places", "places_draw", "frames", "render"],
           f"never: one job, every stage, no trial ({calls})")
        cur = projects.load(pid)
        ok(cur["settings"]["music"] == "скрипка" and cur["settings"]["loras"] == LORAS and cur["settings"]["pic_loras"].get("krea") == PICS["krea"],
           "the project keeps the music, the LoRA and the pictures' LoRA")
        ok(cur["autopilot"]["req"]["stops"] == "never" and cur["autopilot"]["finished"], "... and the level")

        calls.clear()
        pid, outs = _runs("key", pt, calls)
        made.append(pid)
        ok([o.get("paused") for o in outs] == ["storyboard", None] and outs[1]["complete"] and calls == ["write", "hero", "places", "places_draw", "frames", "render"],
           f"key: a job to the storyboard, one more shoots ({calls})")

        calls.clear()
        pid, outs = _runs("every", pt, calls)
        made.append(pid)
        ok([o.get("paused") for o in outs] == ["hero", "places", "frames", "storyboard", None] and outs[-1]["complete"],
           f"every: a pause after each step, «Дальше» runs the next ({[o.get('paused') for o in outs]})")
        ok(calls == ["write", "hero", "places", "places_draw", "frames", "render"], f"... every stage once ({calls})")
        a = projects.load(pid)["autopilot"]
        ok(a["finished"] and not a.get("paused") and not a.get("stopped"), "... finished, no pause left")
        # the pause as the project screen sees it
        calls.clear()
        req = ap.Autopilot(idea=IDEA, video_model="h3", seconds=10, stops="every")
        ap._check(req)
        job = jobs.Job(id="tflowp", params={"project": None}, kind="autopilot", status="running", steps=0)
        job.started = time.time()
        out = asyncio.run(ap.run(job, req))
        made.append(out["project"])
        a = projects.load(out["project"])["autopilot"]
        ok(out == {"project": out["project"], "complete": False, "paused": "hero"} and a["paused"] and a["stopped"] and a["stage"] == "hero"
           and a["done"] == ["write"] and not a.get("finished"), "every, after the script: the project says paused before «Состав»")
        ok(job.progress["auto"]["stops"] == "every" and job.progress["auto"]["stage"] is None, "... the job's bar knows the level")
    finally:
        for pid in made:
            if pid:
                projects.remove(pid)
        pt.undo()


def resume_old() -> None:
    print("«Продолжить» of a project saved before `ask` / `stops`")
    pt = Patch()
    got = {}
    pt(ap, "_check", lambda req, **kw: got.setdefault("req", req))
    pt(ap, "_submit", lambda req, pid, proj: {"ok": True})
    pt(ap, "_busy", lambda pid: False)
    proj = projects.create({"idea": "x", "seconds": 10, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft"})
    try:
        old = ap.Autopilot(idea=IDEA).model_dump()
        old.pop("stops"), old.pop("ask")
        proj["autopilot"] = {"req": old, "done": ["write"], "stage": "hero", "stopped": True}
        projects.save(proj)
        ap.resume(proj["id"])
        ok(got["req"].stops == "never", "no level saved: never, as it ran then")
        got.clear()
        proj["autopilot"]["req"] = {**old, "stops": "every"}
        projects.save(proj)
        ap.resume(proj["id"])
        ok(got["req"].stops == "every", "the level saved: kept")
    finally:
        projects.remove(proj["id"])
        pt.undo()


if __name__ == "__main__":
    levels()
    marks()
    table()
    request()
    runs()
    resume_old()
    print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
    sys.exit(1 if failed else 0)
