"""The home audit of 2026-12-10 («проверь главную, чтобы таких косяков больше не было»): nothing the user chose on the
home is dropped on the way to the video without a word - each pair that cannot work is refused with the reason (400),
each choice that can is kept. «Сделать ролик» (POST /api/autopilot, its estimate), «Открыть на холсте»
(POST /api/graphs/from-home) and «Пишу сам» (an empty storyboard, main._manual_project). No GPU, no LLM.

    .venv\\Scripts\\python.exe tools\\test_home_audit.py
"""
from __future__ import annotations

import asyncio
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import test_home_actors as base  # noqa: E402 - its temp data folder, actors, song and stand-ins
from app import autopilot as ap, graph, projects  # noqa: E402

failed = 0
Patch, cl, MASHA, NOPIC, SID, MODEL = base.Patch, base.cl, base.MASHA, base.NOPIC, base.SID, base.MODEL
STORY = {"idea": "Девушка гуляет по ночному городу", "video_model": "h3", "seconds": 10}


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def status(r) -> tuple[int, str]:
    d = r.json() if r.status_code != 200 else {}
    return r.status_code, str(d.get("detail") or "")


def gnodes(pid: str) -> list:
    return graph.load(pid)["nodes"]


def kinds() -> None:
    print("a kind remembered on the page never drops the actors")
    for w in ("story", "clip"):
        r = ap.Autopilot(what=w, song=SID if w == "clip" else None, idea="x y z", actors=[MASHA])
        ok(ap.what_of(r) == f"{w}_hero" and ap.with_actors(r), f"«{w}» + an actor: {ap.what_of(r)}, the actor plays")
    pt = Patch()
    base.common(pt)
    try:
        for path in ("/api/autopilot/estimate", "/api/autopilot"):
            code, why = status(cl.post(path, {"what": "beat", "song": SID, "actors": [MASHA]}))
            ok(code == 400 and "безликий" in why, f"{path}: a beat clip with an actor - refused, not dropped ({code} {why[:60]})")
        code, why = status(cl.post("/api/autopilot", {"what": "beat", "song": SID, "items": ["x"]}))
        ok(code == 400 and "предмет" in why, f"a beat clip with items - refused, not dropped ({code} {why[:60]})")
    finally:
        pt.undo()


def who() -> None:
    print("«Кто в кадре: никого» beside a hero")
    pt = Patch()
    base.common(pt)
    try:
        hero_photo = {**STORY, "what": "story_hero", "photo": "start.png", "mode": "none"}
        for path in ("/api/autopilot/estimate", "/api/autopilot", "/api/graphs/from-home"):
            code, why = status(cl.post(path, hero_photo))
            ok(code == 400 and "без людей" in why and "фото" in why, f"{path}: nobody + a hero photo - said ({code} {why[:50]})")
        words = {**STORY, "mode": "none", "hero_text": "старый робот на колёсах"}
        for path in ("/api/autopilot/estimate", "/api/autopilot", "/api/graphs/from-home"):
            code, why = status(cl.post(path, words))
            ok(code == 400 and "Герой своими словами" in why, f"{path}: nobody + the hero in words - said ({code} {why[:50]})")
        r = cl.post("/api/autopilot/estimate", {**STORY, "what": "story_start", "photo": "start.png", "mode": "none"})
        ok(r.status_code == 200, f"nobody + the photo as the first frame: fine ({r.status_code})")
        r = cl.post("/api/autopilot/estimate", {**STORY, "mode": "none", "actors": [MASHA]})
        ok(r.status_code == 200 and r.json()["what"] == "story_hero", "nobody + an actor: the actor decides who is in the frame, as before")
        r = cl.post("/api/autopilot/estimate", {**STORY, "mode": "one", "hero_text": "старый робот"})
        ok(r.status_code == 200, "one hero + the words: fine")
    finally:
        pt.undo()


def own_script() -> None:
    print("«Пишу сам» in a story")
    pt = Patch()
    base.common(pt)
    try:
        code, why = status(cl.post("/api/autopilot", {**STORY, "what": "story_hero", "photo": "start.png", "script": "own"}))
        ok(code == 400 and "я сам" in why and "первым кадром" in why, f"«пишу сам» + a hero photo: said ({code} {why[:50]})")
        code, why = status(cl.post("/api/autopilot", {**STORY, "hero_text": "старый робот", "script": "own"}))
        ok(code == 400 and "я сам" in why, f"«пишу сам» + the hero in words: said ({code} {why[:50]})")
        r = ap.Autopilot(**{**STORY, "what": "story_hero", "photo": "start.png", "script": "own"})
        ok(ap.story_misfit(r, script=False) is None, "the canvas keeps the photo hero whatever the script choice")
        # the photo as the first frame: kept in the empty storyboard, scene 1 starts from it; the music in words kept
        req = ap.Autopilot(**{**STORY, "what": "story_start", "photo": "start.png", "script": "own", "music": "тихое пианино"})
        ap._check(req)
        job = SimpleNamespace(params={}, progress={})
        pid = asyncio.run(ap._write_story(job, req, None))
        proj = projects.load(pid)
        photo = proj["settings"].get("photo")
        ok(photo and (projects.folder(pid) / photo).exists(), "«пишу сам» + «Первый кадр»: the photo is in the project")
        ok(proj["plan"]["scenes"][0].get("start_photo") == photo and proj["plan"].get("manual"), "... scene 1 starts from it, the storyboard empty")
        ok(proj["plan"].get("music") == "тихое пианино", "... the music in words kept")
        # «Свои промты» of the home (no photo): as before
        r = cl.post("/api/projects", {"idea": "", "seconds": 10, "mode": "one", "manual": True, "video_model": "h3"})
        p2 = projects.load(r.json()["project"])
        ok(r.status_code == 200 and not p2["settings"].get("photo") and not p2["plan"]["scenes"][0].get("start_photo"), "«Свои промты»: no photo, as before")
        code, why = status(cl.post("/api/projects", {"idea": "", "seconds": 10, "mode": "one", "manual": True, "photo": "gone.png", "photo_start": True}))
        ok(code == 400 and "Фото" in why, f"a photo that is gone: said ({code})")
    finally:
        pt.undo()


def canvas() -> None:
    print("«Открыть на холсте» keeps what «Сделать ролик» keeps")
    pt = Patch()
    base.common(pt)
    try:
        code, why = status(cl.post("/api/graphs/from-home", {**STORY, "actors": ["nobody00"]}))
        ok(code == 400 and "актёр" in why.lower(), f"an actor the Library does not have: said, not skipped ({code} {why[:50]})")
        code, why = status(cl.post("/api/graphs/from-home", {**STORY, "actors": [NOPIC]}))
        ok(code == 400 and "картинки" in why, f"an actor without a picture: said, as «Сделать ролик» says it ({code} {why[:50]})")
        code, why = status(cl.post("/api/graphs/from-home", {"song": SID, "idea": "клуб", "video_model": "h3", "actors": [MASHA, base.PETYA]}))
        ok(code == 400, f"two actors in a clip: said, as «Сделать ролик» says it ({code} {why[:50]})")
        r = cl.post("/api/graphs/from-home", {**STORY, "what": "story_hero", "photo": "start.png", "hero_text": "в красном плаще", "hero_kind": "person"})
        ok(r.status_code == 200, f"a photo hero + the hero in words ({r.status_code})")
        heroes = [n for n in gnodes(r.json()["project"]) if n["type"] == "hero"]
        ok(len(heroes) == 1 and heroes[0]["data"].get("photo") and heroes[0]["data"].get("ru") == "в красном плаще",
           "... one «Герой»: the photo and the words (the words were dropped before)")
        r = cl.post("/api/graphs/from-home", {**STORY, "hero_text": "старый робот", "hero_kind": "robot"})
        h = [n for n in gnodes(r.json()["project"]) if n["type"] == "hero"]
        ok(len(h) == 1 and h[0]["data"].get("ru") == "старый робот" and h[0]["data"].get("kind") == "robot" and not h[0]["data"].get("photo"),
           "the hero in words alone: its own node, as before")
        r = cl.post("/api/graphs/from-home", {**STORY, "mode": "none", "actors": [MASHA]})
        w = next(n for n in gnodes(r.json()["project"]) if n["type"] == "writer")
        ok(r.status_code == 200 and w["data"]["mode"] == "auto", "actors + a remembered «никого»: the actors decide who is in the frame")
        r = cl.post("/api/graphs/from-home", {**STORY, "mode": "several"})
        w = next(n for n in gnodes(r.json()["project"]) if n["type"] == "writer")
        ok(w["data"]["mode"] == "several", "no actors: «Кто в кадре» as picked")
    finally:
        pt.undo()


if __name__ == "__main__":
    try:
        kinds()
        who()
        own_script()
        canvas()
    finally:
        shutil.rmtree(base.tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
