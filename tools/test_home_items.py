"""Library items in the home's video (POST /api/autopilot, /api/projects, /api/clips, /api/graphs/from-home with
`items`) without a GPU or an LLM: the checks and their messages, items alone make no video, plan["items"] with the
photos copied in, the writer told of them and the first hero dressed, the clip's form and the story's carrying them,
the canvas from the home with a «Предмет» node per item, and the clip writer's «Написать» / «Развернуть» on the canvas
putting the clothes into the hero's frames and the props into the frames that name them. Reuses the made-up actors,
song and stand-in writer of test_home_actors.py.

    .venv\\Scripts\\python.exe tools\\test_home_items.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import test_home_actors as base  # noqa: E402 - its temp data folder, actors, song and stand-ins
from app import autopilot as ap, config, graph, graph_io, items, jobs, picture, projects  # noqa: E402
from app.llm import client as llm, writer  # noqa: E402

failed = 0
Patch, cl, MASHA, SID, MODEL = base.Patch, base.cl, base.MASHA, base.SID, base.MODEL
tmp = base.tmp


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def make_item(name: str, kind: str, desc: str, photo: bool = True) -> str:
    a = items.save({"name": name, "kind": kind, "desc_en": desc, "desc_ru": name})
    if photo:
        items.put_image(a["id"], base.png(tmp / "src" / f"{a['id']}.png", (200, 200)))
    return a["id"]


JACKET = make_item("Куртка", "jacket", "a red leather jacket with a wide collar")
GUITAR = make_item("Гитара", "prop", "a red electric guitar with a white pickguard")
CUP = make_item("Чашка", "prop", "a white ceramic cup")
HAT = make_item("Шляпа", "hat", "a black felt fedora")
EXTRA = make_item("Шарф", "accessory", "a long yellow scarf")
NOPHOTO = make_item("Пустой", "prop", "nothing", photo=False)


def status(r) -> tuple[int, str]:
    d = r.json() if r.status_code != 200 else {}
    return r.status_code, str(d.get("detail") or "")


def validation() -> None:
    print("the checks (400 with the reason)")
    pt = Patch()
    base.common(pt)
    try:
        b = {"idea": "Девушка гуляет по городу", "video_model": "h3", "seconds": 10}
        for path in ("/api/autopilot", "/api/projects", "/api/graphs/from-home"):
            c, d = status(cl.post(path, {**b, "items": ["item-00000000"]}))
            ok(c == 400 and "Нет такого предмета" in d, f"{path}: an unknown item: {c} ({d})")
            c, d = status(cl.post(path, {**b, "items": [JACKET, GUITAR, CUP, HAT, EXTRA]}))
            ok(c == 400 and "4" in d, f"{path}: more than 4: {c} ({d})")
            c, d = status(cl.post(path, {**b, "items": [JACKET, JACKET]}))
            ok(c == 400 and "дважды" in d, f"{path}: one item twice: {c} ({d})")
            c, d = status(cl.post(path, {**b, "items": [NOPHOTO]}))
            ok(c == 400 and "Пустой" in d and "фото" in d, f"{path}: an item without a photo: {c} ({d})")
        c, d = status(cl.post("/api/clips", {"song": SID, "items": ["item-00000000"]}))
        ok(c == 400 and "Нет такого предмета" in d, f"/api/clips: an unknown item: {c} ({d})")
        c, d = status(cl.post("/api/autopilot", {"video_model": "h3", "seconds": 10, "items": [JACKET]}))
        ok(c == 400 and ("идею" in d or "idea" in d), f"items alone make no video: {c} ({d})")
        ok(ap.understand(False, False, "", False) == "", "«Поняли так»: items are not in it")
        r = cl.post("/api/autopilot", {**b, "items": [JACKET, GUITAR, CUP, HAT]})
        ok(r.status_code == 200, f"four known items with photos: 200 ({r.status_code})")
        ok(jobs.JOBS[r.json()["id"]].params["req"]["items"] == [JACKET, GUITAR, CUP, HAT], "the job's request keeps them («Продолжить»)")
    finally:
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def forms() -> None:
    print("the clip's and the story's forms")
    req = ap.Autopilot(song=SID, idea="@Гитара на сцене", video_model="ltx23", items=[GUITAR])
    pt = Patch()
    base.common(pt)
    try:
        ap._check(req)
    finally:
        pt.undo()
    ok(req.idea == "Гитара на сцене", "«@Имя» of an item made plain")
    ok(ap._clip_req(req, 0.0, 20.0).items == [GUITAR], "the clip's form carries the items")
    ok(ap._story_req(ap.Autopilot(idea="x y z", items=[JACKET])).items == [JACKET], "the story's form carries them")
    ok(ap._clip_req(ap.Autopilot(song=SID), 0.0, 20.0).items == [] and ap._story_req(ap.Autopilot(idea="x y z")).items == [], "none given: []")


def story_items() -> None:
    print("a story with an actor and items: plan[\"items\"], the writer told, the hero dressed")
    pt = Patch()
    base.common(pt)
    seen: list = []
    pt(writer.client, "session", base.fake_session(seen))
    pt(writer, "_fix_round", lambda *a, **k: asyncio.sleep(0))
    made = []
    try:
        req = ap.Autopilot(idea="@Маша играет на @Гитара у моря", video_model="h3", seconds=10, actors=[MASHA], items=[JACKET, GUITAR],
                           delivery="cinema", look="live_cinema")
        ap._check(req)
        ok(req.idea == "Маша играет на Гитара у моря", "both «@» made plain")
        job = jobs.Job(id="titems1", params={"project": None}, kind="autopilot", status="running", steps=0)
        pid = asyncio.run(ap._write_story(job, req, None))
        made.append(pid)
        cur = projects.load(pid)
        plan, folder = cur["plan"], projects.folder(pid)
        its = plan.get("items") or []
        ok([x["id"] for x in its] == [JACKET, GUITAR] and [x["group"] for x in its] == ["clothes", "props"]
           and all((folder / x["photo"]).exists() and x["photo"] == f"{x['id']}.png" for x in its), "plan[\"items\"]: in order, their photos in the project")
        ok(its[0]["desc_en"] == "a red leather jacket with a wide collar" and its[1]["name"] == "Гитара", "the words the writer and the frames need")
        c = plan["cast"][0]
        # the guitar no scene of the fake writer names: in the hero's hands (items.carry, GPU test 2026-12-11)
        ok(c["outfit_en"] == actors_outfit(MASHA) + ", a red leather jacket with a wide collar, holding a red electric guitar with a white pickguard"
           and "Куртка" in c["outfit_ru"] and c.get("items_carried") == [GUITAR],
           f"the actor wears the jacket and holds the guitar no scene names ({c['outfit_en']!r})")
        wrote = next(x for x in seen if "scenes" in (x["schema"].get("properties") or {}))
        ok("Character 1 wears these clothes of the user's in every scene: a red leather jacket" in wrote["user"]
           and "«Гитара» - a red electric guitar with a white pickguard" in wrote["user"] and "«guitar»" in wrote["user"], "the writer's brief names them")
        ok(cur["settings"].get("items") == [JACKET, GUITAR], "the settings remember the items («Расписать ещё раз»)")
        # the writer's own hero: dressed after it is written
        seen.clear()
        req = ap.Autopilot(idea="Девушка идёт по набережной", video_model="h3", seconds=10, mode="one", items=[JACKET], delivery="cinema", look="live_cinema")
        ap._check(req)
        job = jobs.Job(id="titems2", params={"project": None}, kind="autopilot", status="running", steps=0)
        pid = asyncio.run(ap._write_story(job, req, None))
        made.append(pid)
        c = projects.load(pid)["plan"]["cast"][0]
        ok(c["outfit_en"].endswith(", a red leather jacket with a wide collar"), f"the writer's hero wears it too ({c['outfit_en']!r})")
        # no items: the writer's brief as before
        seen.clear()
        req = ap.Autopilot(idea="Девушка идёт по набережной", video_model="h3", seconds=10, mode="one", delivery="cinema", look="live_cinema")
        ap._check(req)
        job = jobs.Job(id="titems3", params={"project": None}, kind="autopilot", status="running", steps=0)
        pid = asyncio.run(ap._write_story(job, req, None))
        made.append(pid)
        wrote = next(x for x in seen if "scenes" in (x["schema"].get("properties") or {}))
        ok("items" not in projects.load(pid)["plan"] and "objects of the user's" not in wrote["user"] and "clothes of the user's" not in wrote["user"],
           "no items: no key, no words")
        # «Свои промты»: the items in the plan at once
        r = cl.post("/api/projects", {"idea": "Маша", "seconds": 10, "video_model": "h3", "actors": [MASHA], "items": [JACKET], "manual": True})
        made.append(r.json()["project"])
        p = projects.load(r.json()["project"])["plan"]
        ok(r.status_code == 200 and [x["id"] for x in p["items"]] == [JACKET] and "red leather jacket" in p["cast"][0]["outfit_en"], "«Свои промты»: items and the dressed hero")
    finally:
        for p in made:
            projects.remove(p)
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def actors_outfit(aid: str) -> str:
    from app import actors
    return actors.get(aid)["outfit_en"]


def clip_items() -> None:
    print("a clip with items")
    pt = Patch()
    base.common(pt)
    got = {}

    async def write_clip(plan, photo=None, folder=None):
        got.update(plan=json.loads(json.dumps(plan)))
        p = json.loads(json.dumps(plan))
        p.update(title_ru="Клип", style_en="live-action music video, neon light.")
        for s in p["scenes"]:
            s.update(ru="Сцена.", beats_en=["She moves to the beat."], place_en="A neon-lit warehouse.")
        return p

    async def nothing(*a, **k):
        return None
    from app import clip_api
    pt(writer, "write_clip", write_clip)
    pt(llm, "session", base.fake_session([]))
    for nm in ("group_places", "draw_places", "draw_frames"):
        pt(clip_api, nm, nothing)
    pt(picture, "problem", lambda: None)
    made = []
    try:
        r = cl.post("/api/clips", {"song": SID, "idea": "танцует", "actors": [MASHA], "items": [JACKET, CUP], "delivery": "cinema", "look_id": "live_cinema"})
        ok(r.status_code == 200, f"/api/clips: 200 ({r.status_code})")
        pid = r.json()["project"]
        made.append(pid)
        base.run_job(r.json()["job"])
        plan = got["plan"]
        ok([x["id"] for x in plan.get("items") or []] == [JACKET, CUP] and all((projects.folder(pid) / x["photo"]).exists() for x in plan["items"]),
           "the clip's plan has the items before the writer, their photos copied")
        ok("red leather jacket" in plan["cast"][0]["outfit_en"], "the singer (the actor) wears the jacket")
        ok("red leather jacket" in writer._brief(plan) and "«Чашка»" in writer._brief(plan), "the clip writer's brief names them")
    finally:
        for p in made:
            projects.remove(p)
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def canvas() -> None:
    print("the canvas from the home: «Предмет» nodes")
    made = []
    try:
        r = cl.post("/api/graphs/from-home", {"idea": "@Маша и @Гитара", "video_model": "h3", "seconds": 10, "actors": [MASHA], "items": [JACKET, GUITAR]})
        ok(r.status_code == 200, f"from-home: 200 ({r.status_code} {r.json() if r.status_code != 200 else ''})")
        pid = r.json()["project"]
        made.append(pid)
        g = graph.load(pid)
        w = next(n for n in g["nodes"] if n["type"] == "writer")
        hero = next(n for n in g["nodes"] if n["type"] == "hero")
        its = sorted((n for n in g["nodes"] if n["type"] == "item"), key=lambda n: n["position"]["y"])
        ok([n["data"]["item"] for n in its] == [JACKET, GUITAR] and all(n["data"]["items_for"] == w["id"] for n in its), "one node per item, kept for the writer")
        ok([n["data"]["title"] for n in its] == ["Куртка", "Гитара"] and all(n["position"]["x"] == hero["position"]["x"] and n["position"]["y"] > hero["position"]["y"] for n in its),
           "named, under the heroes")
        ok(next(n for n in g["nodes"] if n["type"] == "idea")["data"]["text"] == "@Маша и Гитара", "the item's «@» made plain")
        c = graph.Ctx(projects.load(pid), g)
        ok([x["id"] for x in graph.writer_items(c, w["id"])] == [JACKET, GUITAR], "the writer sees them (writer_items)")
        r = cl.post("/api/graphs/from-home", {"idea": "a b c", "video_model": "h3", "seconds": 10})
        made.append(r.json()["project"])
        g = graph.load(r.json()["project"])
        ok(not any(n["type"] == "item" for n in g["nodes"]), "no items: no item nodes")
        w = next(n for n in g["nodes"] if n["type"] == "writer")
        c = graph.Ctx(projects.load(r.json()["project"]), g)
        ok(graph.writer_items(c, w["id"]) == [] and graph._items_key([]) == [], "no items: the writer's signature as before")
    finally:
        for p in made:
            projects.remove(p)


def canvas_clip() -> None:
    print("the canvas's clip writer: «Написать» and «Развернуть» with items")
    pt = Patch()
    base.common(pt)
    captured: list = []

    async def fake_write_clip(plan, photo=None, folder=None):
        captured.append(json.loads(json.dumps(plan)))
        p = json.loads(json.dumps(plan))
        p.update(title_ru="Тест", style_en="live-action music video, neon light.", format_en="performance")
        if not p.get("cast"):
            p["cast"] = [{"gender": "female", "age": 25, "en": "a 25-year-old woman with long dark hair", "outfit_en": "a silver top", "ru": "", "outfit_ru": ""}]
        for s in p["scenes"]:
            s.update(ru=f"Сцена {s['index'] + 1}.", beats_en=[f"The heroine moves to the beat, moment {s['index'] + 1}."],
                     place_en="A neon-lit warehouse.", framing="medium", camera="static", seed=1000 + s["index"])
            if s["index"] == 0:
                s.update(ru="Она играет на гитаре.", beats_en=["The heroine strums the red guitar."])
            if s.get("shot") == "insert":
                s.update(beats_en=["A guitar lies on the empty floor in the light."], who=[])
        from app import items as items_lib, looks
        looks.apply(p)
        items_lib.dress(p)   # as the writer does after the cast is written
        return p
    pt(writer, "write_clip", fake_write_clip)
    pt(picture, "edit_problem", lambda: "no FLUX.2 Klein")   # no places
    made = []
    try:
        r = cl.post("/api/graphs/from-home", {"song": SID, "idea": "ночной клуб", "video_model": "ltx23", "items": [JACKET, GUITAR], "length": "whole"})
        ok(r.status_code == 200, f"from-home (a clip): 200 ({r.status_code})")
        pid = r.json()["project"]
        made.append(pid)
        g = graph.load(pid)
        w = next(n for n in g["nodes"] if n["type"] == "clip_writer")
        inodes = {n["data"]["item"]: n["id"] for n in g["nodes"] if n["type"] == "item"}
        ok(set(inodes) == {JACKET, GUITAR} and all(n["data"]["items_for"] == w["id"] for n in g["nodes"] if n["type"] == "item"), "item nodes for the clip writer")
        c = graph.Ctx(projects.load(pid), g)
        data = asyncio.run(graph.write_clip(SimpleNamespace(model=MODEL), projects.load(pid), c, graph.node(c.g, w["id"])))
        ok([x["id"] for x in captured[-1].get("items") or []] == [JACKET, GUITAR] and "photo" not in captured[-1]["items"][0], "«Написать»: the writer's plan has the items")
        ok("red leather jacket" in data["plan"]["cast"][0]["outfit_en"], "the hero wears the jacket")
        graph.update(pid, lambda gg: graph.node(gg, w["id"])["data"].update(data))
        c = graph.Ctx(projects.load(pid), graph.load(pid))
        ok(graph.evaluate_node(c, w["id"]).state == "ready", "written: ready (the signature has the items)")
        g = graph.expand(pid, w["id"])
        pics = {n["data"]["scene"]: n for n in g["nodes"] if n["type"] == "picture" and n["data"].get("from") == w["id"] and n["data"].get("scene") is not None}
        refs = {i: [e["source"] for e in g["edges"] if e["target"] == n["id"] and e["targetHandle"] == "ref"] for i, n in pics.items()}
        plan = data["plan"]
        hero_frames = [s["index"] for s in plan["scenes"] if s["index"] in pics and s.get("shot") != "insert"]
        inserts = [s["index"] for s in plan["scenes"] if s["index"] in pics and s.get("shot") == "insert"]
        ok(hero_frames and all(inodes[JACKET] in refs[i] for i in hero_frames), f"the jacket in every frame with the hero ({len(hero_frames)})")
        ok(0 in hero_frames and refs[0][-1] == inodes[GUITAR] and refs[0][-2] == inodes[JACKET], "scene 1 names the guitar: the face, the jacket, then the guitar")
        ok(all(inodes[GUITAR] not in refs[i] for i in hero_frames if i != 0), "the other singer's frames: no guitar")
        ok("The guitar from the third image is in the picture" in pics[0]["data"]["prompt"]
           and "wears the jacket or coat from the second image" in pics[0]["data"]["prompt"], "the frame's words: the jacket and the guitar by their images")
        ins = [s["index"] for s in plan["scenes"] if s.get("shot") == "insert" and s.get("kind") == "new"]
        ok(ins and inserts == ins and all(refs[i] == [inodes[GUITAR]] and pics[i]["data"]["model"] == "flux2"
                                          and "There are no people" in pics[i]["data"]["prompt"] for i in inserts),
           f"the inserts naming the guitar: drawn by FLUX.2 Klein from the guitar only ({len(inserts)})")
        ok(all(len(v) <= config.FLUX2_MAX_REFS for v in refs.values()), "never more than FLUX.2 Klein takes")
        # a writer's frame is not a «Собрать одежду» picture: its own frame prompt (the items by their images) is drawn,
        # not the studio full-body outfit prompt (auto_outfit, 2026-12-10 audit)
        c = graph.Ctx(projects.load(pid), g)
        ok(all(not graph.outfit_on(c, pics[i]["id"]) for i in hero_frames), "the hero's frames with items: no automatic outfit")
        ok(not any(graph.auto_outfit(c, n) for n in c.by.values()), "no writer's picture is an automatic outfit")
        g = graph.expand(pid, w["id"])   # again: the same wires, not twice
        refs2 = {n["data"]["scene"]: [e["source"] for e in g["edges"] if e["target"] == n["id"] and e["targetHandle"] == "ref"]
                 for n in g["nodes"] if n["type"] == "picture" and n["data"].get("from") == w["id"] and n["data"].get("scene") is not None}
        ok(refs2 == refs, "«Развернуть» again: the same references")
    finally:
        for p in made:
            projects.remove(p)
        pt.undo()


def canvas_carry() -> None:
    print("a prop no scene names reaches the hero's frames and scenes (GPU test 2026-12-11: the bouquet)")
    pt = Patch()
    base.common(pt)

    async def fake_write_clip(plan, photo=None, folder=None):
        p = json.loads(json.dumps(plan))
        p.update(title_ru="Тест", style_en="live-action music video, neon light.", format_en="performance")
        if not p.get("cast"):
            p["cast"] = [{"gender": "female", "age": 25, "en": "a 25-year-old woman with long dark hair", "outfit_en": "a silver top", "ru": "", "outfit_ru": ""}]
        for s in p["scenes"]:   # the writer names the cup nowhere
            s.update(ru=f"Сцена {s['index'] + 1}.", beats_en=[f"The heroine moves to the beat, moment {s['index'] + 1}."],
                     place_en="A neon-lit warehouse.", framing="medium", camera="static", seed=1000 + s["index"])
            if s.get("shot") == "insert":
                s.update(beats_en=["Neon light on the empty floor."], who=[])
        from app import items as items_lib, looks
        looks.apply(p)
        items_lib.dress(p)
        return p
    pt(writer, "write_clip", fake_write_clip)
    pt(picture, "edit_problem", lambda: "no FLUX.2 Klein")
    made = []
    try:
        r = cl.post("/api/graphs/from-home", {"song": SID, "idea": "ночной клуб", "video_model": "ltx23", "items": [JACKET, CUP], "length": "whole"})
        pid = r.json()["project"]
        made.append(pid)
        g = graph.load(pid)
        w = next(n for n in g["nodes"] if n["type"] == "clip_writer")
        inodes = {n["data"]["item"]: n["id"] for n in g["nodes"] if n["type"] == "item"}
        c = graph.Ctx(projects.load(pid), g)
        data = asyncio.run(graph.write_clip(SimpleNamespace(model=MODEL), projects.load(pid), c, graph.node(c.g, w["id"])))
        ok("holding a white ceramic cup" in data["plan"]["cast"][0]["outfit_en"], "«Написать»: the cup no scene names is in the hero's hands")
        # an older plan (written before): the cup not carried yet - «Развернуть» carries it
        data["plan"]["cast"][0]["outfit_en"] = data["plan"]["cast"][0]["outfit_en"].replace(", holding a white ceramic cup", "")
        data["plan"]["cast"][0].pop("items_carried", None)
        graph.update(pid, lambda gg: graph.node(gg, w["id"])["data"].update(data))
        g = graph.expand(pid, w["id"])
        plan = data["plan"]
        pics = {n["data"]["scene"]: n for n in g["nodes"] if n["type"] == "picture" and n["data"].get("from") == w["id"] and n["data"].get("scene") is not None}
        refs = {i: [e["source"] for e in g["edges"] if e["target"] == n["id"] and e["targetHandle"] == "ref"] for i, n in pics.items()}
        hero_frames = [s["index"] for s in plan["scenes"] if s["index"] in pics and s.get("shot") != "insert"]
        ok(hero_frames and all(inodes[CUP] in refs[i] for i in hero_frames), f"the cup's picture in every frame with the hero ({len(hero_frames)})")
        ok(all("The cup from the" in pics[i]["data"]["prompt"] and "white ceramic cup" in pics[i]["data"]["prompt"] for i in hero_frames),
           "the frames' words name it")
        prompts_of = {n["data"]["scene"]: n["data"]["text"] for n in g["nodes"] if n["type"] == "prompt" and n["data"].get("from") == w["id"]}
        # LTX shoots a scene from its frame with the motion only (model_prompts): the frame with the cup carries it on
        ok(all("Everything stays as in the picture" in prompts_of[i] for i in hero_frames), "the hero's scenes go on from those frames")
        ins = [i for i in pics if i not in hero_frames]
        ok(all(inodes[CUP] not in refs[i] for i in ins), f"an insert without the hero: no cup ({len(ins)})")
        # the writer placed it: only there
        data["plan"]["scenes"][0].update(ru="Чашка на столе.", beats_en=["A white cup stands on the table."])
        graph.update(pid, lambda gg: graph.node(gg, w["id"])["data"].update(data))
        g = graph.expand(pid, w["id"], "replace")
        refs = {n["data"]["scene"]: [e["source"] for e in g["edges"] if e["target"] == n["id"] and e["targetHandle"] == "ref"]
                for n in g["nodes"] if n["type"] == "picture" and n["data"].get("from") == w["id"] and n["data"].get("scene") is not None}
        others = [i for i in hero_frames if i != 0]
        ok(others and all(inodes[CUP] not in refs[i] for i in others), "the writer named it in scene 1: the other frames keep their hands free")
    finally:
        for p in made:
            projects.remove(p)
        pt.undo()


def story_carry() -> None:
    print("the story writer's «Развернуть»: a prop no scene names in the hero's scenes")
    pt = Patch()
    base.common(pt)
    pt(writer.client, "session", base.fake_session([]))
    pt(writer, "_fix_round", lambda *a, **k: asyncio.sleep(0))
    made = []
    try:
        req = ap.Autopilot(idea="Маша у моря", video_model="h3", seconds=10, actors=[MASHA], items=[GUITAR], delivery="cinema", look="live_cinema")
        ap._check(req)
        job = jobs.Job(id="titems4", params={"project": None}, kind="autopilot", status="running", steps=0)
        sp = asyncio.run(ap._write_story(job, req, None))
        made.append(sp)
        plan = projects.load(sp)["plan"]
        ok("holding a red electric guitar" in plan["cast"][0]["outfit_en"], "the storyboard's writer: carried")
        # the same plan on a canvas writer, as written before the carry
        r = cl.post("/api/graphs/from-home", {"idea": "Маша у моря", "video_model": "h3", "seconds": 10, "actors": [MASHA], "items": [GUITAR]})
        pid = r.json()["project"]
        made.append(pid)
        g = graph.load(pid)
        w = next(n for n in g["nodes"] if n["type"] == "writer")
        old = json.loads(json.dumps(plan))
        old["cast"][0]["outfit_en"] = old["cast"][0]["outfit_en"].replace(", holding a red electric guitar with a white pickguard", "")
        old["cast"][0].pop("items_carried", None)
        old["items"] = [{k: v for k, v in x.items() if k != "photo"} for x in old["items"]]
        graph.update(pid, lambda gg: graph.node(gg, w["id"])["data"].update(plan=old))
        g = graph.expand(pid, w["id"])
        texts = [n["data"]["text"] for n in g["nodes"] if n["type"] == "prompt" and n["data"].get("from") == w["id"]]
        ok(texts and all("red electric guitar" in t for t in texts), f"every scene's prompt has the guitar ({len(texts)})")
    finally:
        for p in made:
            projects.remove(p)
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


if __name__ == "__main__":
    try:
        validation()
        forms()
        story_items()
        clip_items()
        canvas()
        canvas_clip()
        canvas_carry()
        story_carry()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
