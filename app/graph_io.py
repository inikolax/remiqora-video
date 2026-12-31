"""The graph's ways in and out (phase 9, G4/G5): a storyboard -> a new graph project with the same keys (its shots
are taken from the storyboard's cache, nothing is copied), a linear graph -> a new storyboard of own prompts, graph
templates (local files), cleaning unused takes and stale files into the Recycle Bin."""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import uuid
from pathlib import Path
from typing import Optional

from . import config, graph, i18n, post, projects, render
from .planner import prompts

BUILTIN_TEMPLATES = Path(__file__).parent / "graph_templates"
USER_TEMPLATES = config.ROOT / "data" / "graph_templates"
COL, ROW_H = 640, 300   # a prompt and its scene take one column of 640; a row is a chain


def _id() -> str:
    return uuid.uuid4().hex[:8]


def _edge(s: str, sp: str, t: str, tp: str) -> dict:
    return {"id": _id(), "source": s, "sourceHandle": sp, "target": t, "targetHandle": tp}


def _copy_in(src: Path, folder: Path, prefix: str) -> str:
    """A file into the project, its bytes as they are (keys hash the bytes); one copy per source file."""
    name = f"{prefix}_{src.name}"
    if not (folder / name).exists():
        shutil.copyfile(src, folder / name)
    return name


def new_project(name: str, aspect: str, quality: str = "draft", g: Optional[dict] = None,
                extra: Optional[dict] = None) -> dict:
    proj = projects.create({"aspect": aspect, "quality": quality, **(extra or {})})
    proj["type"] = "graph"
    proj["name"] = name.strip() or i18n.L("Граф", "Graph")
    projects.save(proj)
    graph._write(proj["id"], graph.clean(g or starter()))
    return proj


def starter() -> dict:
    """A new graph: one prompt -> one scene -> the assembly -> the output, to start from."""
    p, s, j, o = _id(), _id(), _id(), _id()
    return {"rev": 0, "nodes": [
        {"id": p, "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"title": i18n.L("Сцена 1", "Scene 1"), "text": ""}},
        {"id": s, "type": "scene", "position": {"x": 320, "y": 0}, "data": {"title": i18n.L("Сцена 1", "Scene 1"), "takes": [random.randrange(1, 2**31)], "take": 0}},
        {"id": j, "type": "join", "position": {"x": 680, "y": 0}, "data": {"order": [s]}},
        {"id": o, "type": "output", "position": {"x": 1000, "y": 0}, "data": {"output": {"size": "1080p", "hdr": False, "fps48": False}}}],
        "edges": [_edge(p, "text", s, "prompt"), _edge(s, "clip", j, "clips"), _edge(j, "video", o, "video")]}


# ---------------------------------------------------------------------------------------------------------------
# storyboard -> graph
# ---------------------------------------------------------------------------------------------------------------
def from_storyboard(src: dict) -> dict:
    """«Копия — проект-граф» / «Открыть на холсте» of a video: every scene becomes a Prompt (its composed prompt, word
    for word, a catalogued LoRA's trigger first as the shooting puts it) and a Scene (its seed); a continuation starts
    from the previous scene's last frame; the heroes with a picture and a look become «Герой» nodes (their picture's
    bytes) that give the scenes their faces and start pictures, other start and Ref2VA photos Photo nodes; the video's
    LoRA (by hand, from the look, from the heroes - lora_catalog.applied, minus the ones taken out) one LoRA node into
    every scene, a scene with its own additions («Только для этой сцены») or an older own set its own LoRA node; the
    look (as `look_src`: its words are in the prompts), the pictures' LoRA and the frame go into the graph's settings; the track a Track and a Music
    node; the output its own. The keys are the storyboard's, so its shots are found in its cache (`cache_from`)."""
    from . import lora_catalog, looks, videomodels
    from . import loras as lora_lib
    plan, st = src.get("plan") or {}, src.get("settings") or {}
    if not plan.get("scenes"):
        raise ValueError(i18n.L("Раскадровки нет", "No storyboard"))
    bad = [s["index"] + 1 for s in plan["scenes"] if not prompts.is_written(s)]
    if bad:
        raise ValueError(i18n.L("Сцены без промта: ", "Scenes without a prompt: ") + ", ".join(map(str, bad)))
    # the video's look is in its prompts already (composed by the storyboard): kept as a record (`look_src` - what the
    # canvas says it came with), not as the graph's «Стиль проекта», which would put its words in front once more and
    # change every key (the shots would not be found)
    style = {k: plan[k] if k in plan else st[k] for k in looks.KEYS if k in plan or k in st}
    proj = new_project(f"{src.get('name') or i18n.L('Ролик', 'Video')} · {i18n.L('граф', 'graph')}", st.get("aspect", "16:9"), st.get("quality", "draft"),
                       {"nodes": [], "edges": []}, {"cache_from": [src["id"]], "from_storyboard": src["id"], **({"look_src": style} if style else {}),
                                                    **({"pic_loras": st["pic_loras"]} if st.get("pic_loras") else {}),
                                                    **({"video_model": st["video_model"]} if st.get("video_model") else {})})   # the same model: its shots are the same keys
    proj["lang"] = i18n.plan_lang(src.get("plan"))   # its lines are the storyboard's, in its language
    projects.save(proj)
    folder, sfolder = projects.folder(proj["id"]), projects.folder(src["id"])
    nodes, edges = [], []
    photos: dict[str, str] = {}   # source file -> the Photo or «Герой» node that gives it
    key = lambda p: str(Path(p).resolve()).lower()  # noqa: E731

    # the heroes: a picture and a look - a «Герой» node, its picture the same bytes (the scenes' keys stay)
    hy = -320.0
    for k, c in enumerate(plan.get("cast") or [] if plan.get("mode") != "none" else []):
        pic = sfolder / c["photo"] if c.get("photo") else None
        if not pic or not pic.exists() or not (c.get("en") or "").strip():
            continue
        nid = _id()
        nodes.append({"id": nid, "type": "hero", "position": {"x": -680, "y": hy},
                      "data": {"title": c.get("name") or i18n.L(f"Герой {k + 1}", f"Hero {k + 1}"),
                               **{f: c[f] for f in ("gender", "age", "en", "outfit_en", "ru", "outfit_ru", "kind") if c.get(f)},
                               "photo": _copy_in(pic, folder, "hero")}})
        photos[key(pic)] = nid
        hy += 300

    def photo(path: Path, y: float) -> str:
        if key(path) not in photos:
            nid = _id()
            nodes.append({"id": nid, "type": "photo", "position": {"x": -340, "y": y},
                          "data": {"file": _copy_in(path, folder, "photo"), "title": path.name}})
            photos[key(path)] = nid
        return photos[key(path)]

    def lora_node(items: list[dict], title: str, x: float, y: float, every: bool = False) -> str:
        nid = _id()
        nodes.append({"id": nid, "type": "lora", "position": {"x": x, "y": y},
                      "data": {"title": title, "items": [{"id": i["id"], "strength": i.get("strength", 0.8), **({"speed": i["speed"]} if i.get("speed") else {})}
                                                         for i in items], **({"every": True} if every else {})}})
        return nid

    video_loras = lora_catalog.applied(src)
    lora = lora_node(video_loras, i18n.L("LoRA ролика", "The video's LoRA"), -340, -320, True) if video_loras else None
    row, col, scene_ids = -1, 0, []
    for s in plan["scenes"]:
        if s["kind"] == "new" or row < 0 or col == 6:
            row, col = row + 1, 0
        x, y = col * COL, row * ROW_H
        col += 1
        p, sc = _id(), _id()
        title = i18n.L(f"Сцена {s['index'] + 1}", f"Scene {s['index'] + 1}")
        loras = render.loras_of(st, s, video_loras)
        text, lines = prompts.split_lines(plan, s)
        sh_id = videomodels.shooter(render.scene_spec(plan, st, s)[0]).id   # its trigger as shoot_scene puts it in (the same key)
        text = lora_catalog.with_triggers(text, lora_lib.for_model(loras, sh_id), sh_id)
        nodes.append({"id": p, "type": "prompt", "position": {"x": x, "y": y},
                      "data": {"title": title, "text": text, "ru": s.get("ru", ""), **({"lines": lines} if lines else {})}})
        nodes.append({"id": sc, "type": "scene", "position": {"x": x + 300, "y": y},
                      "data": {"title": title, "takes": [render._seed(plan, s)], "take": 0}})
        edges.append(_edge(p, "text", sc, "prompt"))
        src_s = prompts.from_of(plan, s)
        if src_s is not None and scene_ids:   # a continuation: from the scene it names, or the one just before it
            edges.append(_edge(scene_ids[src_s["index"]], "frame", sc, "start"))
        elif prompts.starts_from_photo(s) and (sfolder / s["start_photo"]).exists():
            edges.append(_edge(photo(sfolder / s["start_photo"], y), "image", sc, "start"))
        for r in render.ref_photos(src, plan, s):
            edges.append(_edge(photo(r, y + 40), "image", sc, "faces"))
        if loras != video_loras:   # the scene's own additions over the video's (or an older scene's own set)
            if loras:
                edges.append(_edge(lora_node(loras, i18n.L(f"LoRA сцены {s['index'] + 1}", f"Scene {s['index'] + 1} LoRA"), x, y + 190), "lora", sc, "lora"))
        elif lora:
            edges.append(_edge(lora, "lora", sc, "lora"))
        scene_ids.append(sc)
    x_end = 6 * COL + 40
    j, o = _id(), _id()
    nodes.append({"id": j, "type": "join", "position": {"x": x_end, "y": 0}, "data": {"order": scene_ids}})
    edges += [_edge(sc, "clip", j, "clips") for sc in scene_ids]
    last = j
    track = st.get("track")
    if track and (sfolder / track["file"]).exists():
        t, m = _id(), _id()
        name = _copy_in(sfolder / track["file"], folder, "track")
        nodes.append({"id": t, "type": "track", "position": {"x": x_end, "y": 260}, "data": {"file": name, "name": track.get("name") or name}})
        nodes.append({"id": m, "type": "music", "position": {"x": x_end + 320, "y": 120},
                      "data": {k: track[k] for k in ("volume", "scene_volume", "offset", "fade_in", "fade_out") if k in track}})
        edges += [_edge(j, "video", m, "video"), _edge(t, "audio", m, "audio")]
        last = m
    nodes.append({"id": o, "type": "output", "position": {"x": x_end + 660, "y": 0}, "data": {"output": post.output_of(st)}})
    edges.append(_edge(last, "video", o, "video"))
    graph._write(proj["id"], graph.clean({"rev": 0, "nodes": nodes, "edges": edges}))
    return proj


# ---------------------------------------------------------------------------------------------------------------
# the home -> a canvas («Открыть на холсте»): what was chosen on the home as the graph's own nodes
# ---------------------------------------------------------------------------------------------------------------
def home_loras(req, video_model: str) -> tuple[list[dict], dict]:
    """The home's LoRA for a canvas: (the video's - by hand, then what the look and the actors bring for this video
    model's family; the pictures' {"krea": [...], "flux2": [...]} - by hand plus what they bring for those)."""
    from . import actors, looks, lora_catalog, videomodels
    fam = lora_catalog.family(videomodels.shooter(videomodels.card(video_model)).id)
    video = [{"id": x["id"], "strength": lora_catalog.clamp(x.get("strength", 0.8))} for x in req.loras or [] if isinstance(x, dict) and x.get("id")]
    pics = {m: [dict(x) for x in (req.pic_loras or {}).get(m) or [] if isinstance(x, dict) and x.get("id")] for m in lora_catalog.PICTURE}
    brought = []
    if str(req.look or "").startswith("my_"):
        brought += lora_catalog.clean_attached((looks.mine_of(req.look) or {}).get("loras"))
    for aid in req.actors or []:
        if actors.exists(aid):
            brought += lora_catalog.clean_attached(actors.get(aid).get("loras"))
    for a in brought:
        if a["model"] == fam and not any(x["id"] == a["id"] for x in video):
            video.append({"id": a["id"], "strength": a["strength"]})
        elif a["model"] in pics and not any(x["id"] == a["id"] for x in pics[a["model"]]):
            pics[a["model"]].append({"id": a["id"], "strength": a["strength"]})
    return video, {m: v for m, v in pics.items() if v}


_PHOTO_ALIASES = ("person", "outfit", "place")   # a template's photo nodes top to bottom, as the home names them


def _photo_nodes(g: dict) -> list:
    return sorted((n for n in g["nodes"] if n["type"] == "photo"),
                  key=lambda n: ((n.get("position") or {}).get("y", 0), (n.get("position") or {}).get("x", 0)))


def photo_titles(tid: str, ids: dict) -> dict:
    """A built-in template's «Фото» titles in both languages (its file and its English twin) -> the new node id (`ids`: the
    template's id -> the new graph's), so a photo is found by «Человек» or «Person» whatever the interface's language."""
    out: dict = {}
    if not tid or tid.startswith("user:"):
        return out
    for f in (BUILTIN_TEMPLATES / f"{tid}.json", BUILTIN_TEMPLATES / "en" / f"{tid}.json"):
        try:
            t = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for n in t.get("nodes") or []:
            title = str((n.get("data") or {}).get("title") or "").strip().lower()
            if n.get("type") == "photo" and title and n.get("id") in ids:
                out.setdefault(title, ids[n["id"]])
    return out


def fill_photos(pid: str, files: dict, titles: Optional[dict] = None) -> None:
    """Put pictures into a project's «Фото» nodes: `files` maps a node (its title, case-insensitive, or `person` /
    `outfit` / `place` = the nth photo node from the top) to a picture file; each is copied into the project like
    from_home does. `titles`: more titles -> node id (photo_titles: the other language's). ValueError for a key that
    names no photo node."""
    g = graph.load(pid)
    nodes = _photo_nodes(g)
    folder = projects.folder(pid)
    for key, src in files.items():
        k = key.strip().lower()
        node = next((n for n in nodes if str((n.get("data") or {}).get("title", "")).strip().lower() == k), None)
        if node is None and k in (titles or {}):
            node = next((n for n in nodes if n["id"] == titles[k]), None)
        if node is None and k in _PHOTO_ALIASES and _PHOTO_ALIASES.index(k) < len(nodes):
            node = nodes[_PHOTO_ALIASES.index(k)]
        if node is None:
            raise ValueError(i18n.L(f"В графе нет узла «Фото» «{key}»", f"The graph has no photo node «{key}»"))
        node["data"]["file"] = _copy_in(Path(src), folder, "photo")
    graph._write(pid, g)


def empty_photos(pid: str) -> list:
    """The titles of the project's «Фото» nodes that hold no picture yet - and that something needs: a slot of the
    «Конструктор одежды» (a piece wired only into «Собрать одежду» pictures, not as the person) may stay empty."""
    g = graph.load(pid)
    return [str((n.get("data") or {}).get("title") or n["id"]) for n in _photo_nodes(g)
            if not (n.get("data") or {}).get("file") and not graph.outfit_slot(g, n["id"])]


def home_inputs(req, what: str) -> dict:
    """The checks of a home-like request (`req`: autopilot.Autopilot, `what`: its kind, not the beat clip) that from_home
    and the «Собрать граф» form (graph_build.py) share, each refusal a 400 with the autopilot's own words: the kind and
    what was given (misfit, story_misfit), the frame, the Library items, the video model, the actors, the photo.
    -> {clip, items (ids), vm, cast (actor ids), photo (the picture's Path in COMFY_INPUT, or None)}."""
    from fastapi import HTTPException
    from . import actors, autopilot, items, videomodels
    from .engine import graphs as engine_graphs
    clip = what.startswith("clip")
    # a clip with an actor leaves the photo out (the actor is its hero, as the home sends it); a story's photo beside
    # actors can only be its first frame - the autopilot's own rule says the rest
    given_photo = bool(req.photo) and not (clip and req.actors)
    if why := autopilot.misfit(what, bool(req.song), given_photo, req.idea, bool(req.actors)):
        raise HTTPException(400, why)
    if why := autopilot.story_misfit(req, script=False):   # «Кто в кадре: никого» beside a hero photo or the hero in words: said, not dropped
        raise HTTPException(400, why)
    if req.aspect not in engine_graphs.ASPECTS:
        raise HTTPException(400, i18n.L(f"Неизвестный формат кадра: {req.aspect}", f"Unknown frame format: {req.aspect}"))
    try:   # the Library items: known, each with a photo, at most items.MAX_ITEMS (400 with the reason, as the autopilot)
        its = [a["id"] for a in items.checked(getattr(req, "items", None) or [])]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    vm = req.video_model or (videomodels.clip_default() if clip else videomodels.default())
    if not videomodels.offered(vm):
        raise HTTPException(400, i18n.L(f"Неизвестная модель: {vm}", f"Unknown model: {vm}"))
    try:   # the actors: known, each with a picture, one in a clip (400 with the reason, as the autopilot - never skipped quietly)
        cast = [a["id"] for a in actors.checked(req.actors or [], clip=clip)] if what in autopilot.HERO_WHATS else []
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    photo = None
    if given_photo and not (cast and what != "story_start"):   # with actors the photo is only a story's first frame (misfit)
        photo = config.COMFY_INPUT / Path(req.photo).name
        if not photo.exists():
            raise HTTPException(400, i18n.L("Фото не найдено, загрузите его снова", "Photo not found, upload it again"))
    return {"clip": clip, "items": its, "vm": vm, "cast": cast, "photo": photo}


def home_settings(req, vm: str) -> tuple[dict, list[dict]]:
    """A home-like request's project settings beyond the frame and the quality: the look («Стиль проекта», a saved «Мой
    вид» as its snapshot), the pictures' LoRA, the video model (none for H3, the default). -> (those settings, the
    video's LoRA for one «LoRA» node: by hand + what the look and the actors bring, home_loras)."""
    from . import looks
    video, pics = home_loras(req, vm)
    style = looks.choose({}, req.delivery or looks.AUTO, req.look or looks.AUTO, req.look_own or "")
    return {**{k: v for k, v in style.items() if k in looks.KEYS}, **({"pic_loras": pics} if pics else {}),
            **({"video_model": vm} if vm != "h3" else {})}, video


def home_heroes(req, what: str, cast: list, photo: Optional[Path], folder: Path) -> list[dict]:
    """The «Герой» nodes' data of a home-like request, in cast order: each Library actor (`actor`), else the photo's hero
    (a story_hero / clip_hero photo, copied into the project) with the hero in words if any, else the hero in words alone
    (a story without actors). The story's first frame is not a hero (from_home lays it out as a «Фото»)."""
    from . import actors
    out = [{"title": actors.get(aid).get("name") or i18n.L(f"Герой {k + 1}", f"Hero {k + 1}"), "actor": aid} for k, aid in enumerate(cast)]
    # the hero in words (a story without actors): its own node, or the words of the photo's hero - «Сделать ролик» keeps
    # both too (story.plan_for: the words are the look, the photo the face); the canvas dropped the words (2026-12-10)
    words = {"ru": req.hero_text.strip(), **({"kind": req.hero_kind} if req.hero_kind and req.hero_kind != "person" else {})} \
        if not cast and not what.startswith("clip") and (req.hero_text or "").strip() else {}
    if photo and what in ("clip_hero", "story_hero"):
        out.append({"title": i18n.L("Герой с фото", "Hero from the photo"), "photo": _copy_in(photo, folder, "hero"), **words})
    elif words:
        out.append({"title": i18n.L("Герой", "Hero"), **words})
    return out


def lora_node(video: list[dict]) -> dict:
    """The data of the video's one «LoRA» node («для всех сцен»: graph.wire_every_lora wires it into every scene)."""
    return {"title": i18n.L("LoRA ролика", "The video's LoRA"), "items": video, "every": True}


def item_nodes(its: list[str], wid: str) -> list[dict]:
    """The data of a «Предмет» node per Library item, kept for the writer `wid` (`items_for`): its «Написать» is told of
    them, its «Развернуть» puts their photos into the frames (graph.writer_items, expand_clip)."""
    from . import items
    return [{"title": items.get(iid).get("name") or i18n.L(f"Предмет {k + 1}", f"Item {k + 1}"), "item": iid, "items_for": wid}
            for k, iid in enumerate(its)]


def song_data(sid: str, length: str = "whole", start: float = 0.0, seconds: Optional[float] = None, folder: Optional[Path] = None) -> dict:
    """A «Песня» node's data for a song of the library and its piece (the home's choice: whole | best | own from `start`,
    `seconds` long; a length with seconds but not «whole» is the best piece of that length), its file copied into the
    project `folder`."""
    from . import song
    src = song.file_of(sid)
    fname = f"song_{sid}{src.suffix.lower()}"
    if folder is not None and not (folder / fname).exists():
        shutil.copyfile(src, folder / fname)
    length = "own" if length == "own" else "best" if length == "best" or (seconds and length != "whole") else "whole"
    return {"song": sid, "file": fname, "name": song.name_of(sid), "length": length,
            **({"start": round(float(start or 0), 3)} if length == "own" else {}),
            **({"seconds": float(seconds)} if length != "whole" and seconds else {})}


def writer_switches(req) -> dict:
    """The story writer's «Кадры», «Места» and «Герой» from the home's / the form's request (the autopilot's `frames`,
    `places`, `hero`): graph.expand draws the hero's portrait, the places and the start frames as the autopilot does."""
    from . import autopilot
    frames = bool(getattr(req, "frames", True) or autopilot.needs_frame(getattr(req, "look", "") or ""))
    return {"frames": frames, "places": frames and bool(getattr(req, "places", True)), "hero": bool(getattr(req, "hero", True))}


def from_home(req) -> dict:
    """«Открыть на холсте» of the home (`req`: the autopilot's request, autopilot.Autopilot - the same fields «Сделать
    ролик» sends): a graph project with the home's frame, quality, model and look («Стиль проекта», a saved «Мой вид»
    as its snapshot), and as nodes: the idea, the heroes (a Library actor as a «Герой» with `actor`, the photo as a
    «Герой» with that picture, the hero in words), the writer (a story: «Сценарист» with the length, who is in the frame
    and the music; a clip: «Песня» with its piece and «Сценарист клипа»), and the LoRA - the video's one «LoRA» node
    («для всех сцен»: wired into every scene the writer lays out), the pictures' in the settings. Nothing is written or
    drawn: the canvas opens with everything the home had, its buttons do the rest."""
    from fastapi import HTTPException
    from . import actors, autopilot, items, song
    what = autopilot.what_of(req)
    if what == "beat":
        raise HTTPException(400, i18n.L("Бит-клип открывается своей кнопкой — у него свой холст", "A beat clip opens by its own button — it has its own canvas"))
    inp = home_inputs(req, what)
    clip, its, vm, cast, photo = inp["clip"], inp["items"], inp["vm"], inp["cast"], inp["photo"]
    extra, video = home_settings(req, vm)
    idea = (req.idea or "").strip()
    if its:   # the items' «@Имя» in the words: plain names (the actors' marks stay as they always did)
        idea = actors.unmention(idea, [items.get(i).get("name") or "" for i in its])
    name = (idea.splitlines()[0][:60] if idea else "") or (Path(song.name_of(req.song)).stem if clip and req.song else "") or i18n.L("Холст", "Canvas")
    proj = new_project(name, req.aspect, "draft" if req.quality == "draft" else "final", {"nodes": [], "edges": []}, {**extra, "from_home": True})
    folder = projects.folder(proj["id"])
    nodes, edges = [], []

    def add(t: str, x: float, y: float, data: dict) -> str:
        nid = _id()
        nodes.append({"id": nid, "type": t, "position": {"x": x, "y": y}, "data": data})
        return nid

    idea_id = add("idea", 0, 0, {"title": i18n.L("Идея", "Idea") if not clip else i18n.L("Идея или настроение", "Idea or mood"), "text": idea})
    heroes = [add("hero", 0, 200 + k * 260, d) for k, d in enumerate(home_heroes(req, what, cast, photo, folder))]
    first_id = None
    if photo and what == "story_start":   # the story's first frame: on the canvas to wire into the first scene
        first_id = add("photo", -340, 200, {"title": i18n.L("Первый кадр", "First frame"), "file": _copy_in(photo, folder, "photo")})
    if clip:
        sid = add("song", 0, -220, {"title": i18n.L("Песня", "Song"), **song_data(req.song, req.length, req.start, req.seconds, folder)})
        w = add("clip_writer", 380, 0, {"title": i18n.L("Сценарист клипа", "Clip writer")})
        edges.append(_edge(sid, "song", w, "song"))
        edges.append(_edge(idea_id, "text", w, "idea"))
        if heroes:
            edges.append(_edge(heroes[0], "look", w, "cast"))
    else:
        w = add("writer", 380, 0, {"title": i18n.L("Сценарист", "Writer"), "seconds": int(req.seconds or 30),
                                   # Library actors decide who is in the frame (story.check_form): «Кто в кадре» is theirs
                                   "mode": "auto" if cast or req.mode not in ("auto", "one", "several", "none") else req.mode,
                                   **({"music": req.music.strip()} if (req.music or "").strip() else {}),
                                   "ref_photo": bool(cast or (photo and what == "story_hero")),
                                   # the autopilot's switches: the hero's portrait, the places and the scenes' start frames
                                   # (graph.expand draws them as the autopilot's story does; a look drawn by every frame forces them)
                                   **writer_switches(req)})
        edges.append(_edge(idea_id, "text", w, "idea"))
        edges += [_edge(h, "look", w, "cast") for h in heroes]
        if first_id:   # «Развернуть в сцены» starts the first scene from this picture (graph.expand)
            next(n for n in nodes if n["id"] == first_id)["data"]["start_for"] = w
    y = 200 + max(1, len(heroes)) * 260
    if video:
        add("lora", 0, y, lora_node(video))
        y += 260
    # the Library items: a «Предмет» node each under the heroes, kept for this writer (`items_for`)
    for k, d in enumerate(item_nodes(its, w)):
        add("item", 0, y + k * 260, d)
    graph._write(proj["id"], graph.clean({"rev": 0, "nodes": nodes, "edges": edges}))
    return projects.load(proj["id"])


# ---------------------------------------------------------------------------------------------------------------
# graph -> storyboard
# ---------------------------------------------------------------------------------------------------------------
def to_storyboard(proj: dict) -> dict:
    """«Собрать раскадровку»: only a linear graph - one output, one assembly, every clip a 5 s scene whose prompt is a
    text node and which starts from nothing, from a photo or from the scene just before it; one set of LoRA. Faces
    (Ref2VA) become the cast - one character per photo, a hero's look with it - and each scene lists its own
    (`faces`, prompts.photo_people), in its order. The result is a storyboard of own prompts (manual) with the same
    seeds and keys; the shots it needs are linked (hard links, not copies) into its scenes/."""
    from .llm import writer
    from .planner import check
    g = graph.load(proj["id"])
    c = graph.Ctx(proj, g)
    outs = graph.outputs_of(g)
    if len(outs) != 1:
        raise ValueError(i18n.L("Нужен ровно один «Выход» (сейчас: %d)", "Exactly one «Output» is needed (now: %d)") % len(outs))
    o = outs[0]
    up = c.inputs(o, "video")
    if not up:
        raise ValueError(i18n.L("«Выход» ни к чему не подключён", "«Output» is not connected to anything"))
    v, track_node, music_node = up[0][0], None, None
    if c.by[v]["type"] == "music":
        music_node = c.by[v]
        a = c.inputs(v, "audio")
        track_node = c.by[a[0][0]] if a else None
        if track_node and (track_node["type"] not in ("track", "song") or not track_node["data"].get("file")):
            # a «Звук сцены» (or an empty track) has no file of its own: it used to fail with a KeyError, now it is said
            raise ValueError(i18n.L("«Музыка» берёт звук не из файла «Трека» или «Песни»: в раскадровку такой звук не переносится",
                                    "«Music» takes its sound from neither a «Track» nor a «Song» file: such a sound does not go into a storyboard"))
        vv = c.inputs(v, "video")
        if not vv:
            raise ValueError(i18n.L("«Музыка» без ролика на входе", "«Music» has no video at its input"))
        v = vv[0][0]
    if c.by[v]["type"] != "join":
        raise ValueError(i18n.L("Перед выходом должна быть «Склейка»", "A «Join» must come before the output"))
    folder = projects.folder(proj["id"])
    ids = graph.join_order(c, v)
    if not ids:
        raise ValueError(i18n.L("В склейке нет сцен", "The join has no scenes"))
    scenes_out, loras = [], None
    faces: dict[str, dict] = {}   # a photo's hash -> {path, hero node}: the cast, in order of first appearance
    for k, sid in enumerate(ids):
        n = c.by[sid]
        name = n["data"].get("title") or i18n.L("Сцена", "Scene")
        if n["type"] != "scene":
            raise ValueError(i18n.L(f"В склейке «{name}» — не сцена", f"«{name}» in the join is not a scene"))
        if graph.seconds_of(n) != graph.LENGTH_S:
            raise ValueError(i18n.L(f"«{name}» длиной {graph.seconds_of(n)} с: в раскадровке все сцены по {graph.LENGTH_S} с",
                                     f"«{name}» is {graph.seconds_of(n)} s long: in a storyboard every scene is {graph.LENGTH_S} s"))
        # what a storyboard's scene cannot hold: said, never dropped quietly (the inputs were left out until 2026-12-10)
        lost = [lbl for port, lbl in (("end", i18n.L("«конец»", "«end»")), ("voice", i18n.L("«голос»", "«voice»")),
                                      ("sound", i18n.L("«звук»", "«sound»")), ("clip", i18n.L("«сцена»", "«scene»")))
                if c.inputs(sid, port)]
        if lost:
            raise ValueError(i18n.L(f"«{name}»: в раскадровку не переносятся входы {', '.join(lost)} — уберите их связи или снимайте на холсте",
                                    f"«{name}»: the {', '.join(lost)} inputs do not go into a storyboard — remove their links or shoot on the canvas"))
        if graph.scene_card(c, n)[0] is not c.card:
            raise ValueError(i18n.L(f"«{name}» снимается своей моделью: в раскадровке у всех сцен одна модель",
                                    f"«{name}» is shot by its own model: in a storyboard every scene has one model"))
        text = graph.scene_text(c, sid)
        if not text:
            raise ValueError(i18n.L(f"«{name}»: нет промта", f"«{name}»: no prompt"))
        mine = []
        for s_id, sp in c.inputs(sid, "faces"):
            f = graph._out(c, s_id, sp)
            if not f.path or not f.path.exists():
                raise ValueError(i18n.L(f"«{name}»: фото для лица ещё нет — снимите или загрузите его",
                                         f"«{name}»: no face photo yet — shoot or upload it"))
            h = render.file_sha(f.path)
            faces.setdefault(h, {"path": f.path, "hero": c.by[s_id] if c.by[s_id]["type"] == "hero" else None})
            mine.append(list(faces).index(h) + 1)
        start, start_photo = c.inputs(sid, "start"), None
        from_scene = graph.start_scene(c, sid)
        cont = bool(k) and from_scene in ids[:k]   # from the scene before it, or from any earlier one («from»)
        if start and not cont:   # a picture as the first frame: a photo, a drawn picture, a hero's photo
            f = graph._out(c, *start[0])
            if c.by[start[0][0]]["type"] not in ("photo", "picture", "hero") or not f.path or not f.path.exists():
                raise ValueError(i18n.L(f"«{name}» стартует не с кадра более ранней сцены и не с готовой картинки",
                                         f"«{name}» starts neither from an earlier scene's frame nor from a ready picture"))
            start_photo = f.path
        mine_loras = [x for s_id, _ in c.inputs(sid, "lora") for x in graph.evaluate_node(c, s_id).loras]
        ls = sorted((x["id"], round(float(x["strength"]), 3)) for x in mine_loras)
        if loras is not None and ls != sorted((x["id"], round(float(x["strength"]), 3)) for x in loras):
            raise ValueError(i18n.L("У сцен разные LoRA: в раскадровке один набор на весь ролик",
                                "The scenes have different LoRAs: a storyboard has one set for the whole video"))
        loras = loras if loras is not None else mine_loras
        a = graph.evaluate_node(c, sid)
        if a.state == "ready" and a.text and a.text != text and a.text == graph.scene_text(c, sid, legacy=True):
            text = a.text   # a 0.3.0 shot made before a drawn look rewrote the prompt: it is kept as it was shot
        scenes_out.append({"text": text, "seed": graph.seed_of(n), "kind": "continue" if cont else "new",
                           "from": ids.index(from_scene) if cont else None,
                           "start_photo": start_photo, "key": a.key if a.state in ("ready", "todo") else None, "faces": mine})
    st = proj.get("settings") or {}
    n_sc = len(scenes_out)
    out_set = post.output_of({"output": c.by[o]["data"].get("output") or {"size": "1080p"}})
    mode = "none" if not faces else "one" if len(faces) == 1 else "several"
    settings = {"idea": proj.get("name") or "", "seconds": n_sc * graph.LENGTH_S, "aspect": c.aspect, "mood": "", "mode": mode,
                "music": "", "photo_start": False, "seed": -1, "manual": True, "model": None, "quality": c.quality,
                "loras": loras or [], "output": out_set, "rtx": out_set["size"] != "off",
                **({"video_model": st["video_model"]} if st.get("video_model") else {})}
    sb = projects.create(settings)
    sfolder = projects.folder(sb["id"])
    plan = writer.new_plan(proj.get("name") or "", n_sc * graph.LENGTH_S, mode, seed=random.randrange(100000))
    plan["manual"] = True
    plan["lang"] = i18n.plan_lang(proj)   # the graph's lines, in its language
    plan["scenes"] = plan["scenes"][:n_sc]
    if faces:   # Ref2VA: a character per photo; the scenes name theirs, so the others are shot without
        plan["cast"] = [_face_cast(f, sfolder, i) for i, f in enumerate(faces.values())]
        plan["ref_photo"] = True
    from . import edit
    edit.ensure_ids(plan)
    for s, x in zip(plan["scenes"], scenes_out):
        s.update(raw=x["text"], locked=True, source="user", kind=x["kind"], seed=x["seed"])
        if x["from"] is not None and x["from"] != s["index"] - 1:
            s["from"] = plan["scenes"][x["from"]]["id"]
        if x["start_photo"]:
            s["start_photo"] = _copy_in(x["start_photo"], sfolder, "start")
        if faces:
            s["faces"] = x["faces"]
            if mode == "several":
                s["who"] = sorted(x["faces"])
    sb["plan"] = check.plan(plan)
    if track_node and (folder / track_node["data"].get("file", "")).exists():
        name = _copy_in(folder / track_node["data"]["file"], sfolder, "track")
        from . import music
        sb["settings"]["track"] = {**music.DEFAULTS, **{k: music_node["data"][k] for k in music.DEFAULTS if k in music_node["data"]},
                                   "file": name, "name": track_node["data"].get("name") or name}
    sb["name"] = f"{proj.get('name') or i18n.L('Граф', 'Graph')} · {i18n.L('раскадровка', 'storyboard')}"
    projects.save(sb)
    # the shots: linked, so «Снять ролик» finds them (a storyboard reads only its own scenes/)
    (sfolder / "scenes").mkdir(exist_ok=True)
    for x in scenes_out:
        hit = c.cached_shot(x["key"]) if x["key"] else None
        for p in hit or ():
            dst = sfolder / "scenes" / p.name
            if not dst.exists():
                try:
                    os.link(p, dst)
                except OSError:
                    shutil.copyfile(p, dst)
    return sb


def _face_cast(f: dict, sfolder: Path, i: int) -> dict:
    """A character of a storyboard made from a graph: the photo (its bytes - the key hashes them) and, when the face
    came from a «Герой», his look; from a plain photo only the photo."""
    d = (f["hero"] or {}).get("data") or {}
    c = {k: d.get(k, "") for k in ("gender", "age", "en", "ru", "outfit_en", "outfit_ru")}
    c["ru"] = c["ru"] or i18n.L(f"Лицо с фото {f['path'].name}", f"Face from the photo {f['path'].name}")
    c["photo"] = _copy_in(f["path"], sfolder, f"face{i + 1}")
    return c


# ---------------------------------------------------------------------------------------------------------------
# templates
# ---------------------------------------------------------------------------------------------------------------
def _slug(name: str) -> str:
    s = re.sub(r"[^\w-]+", "-", name.strip().lower(), flags=re.UNICODE).strip("-")
    return (s or "shablon")[:60]


# what a template asks the user to bring: the root nodes of these types, when they hold nothing yet (key: the fields
# that make them «filled»)
_NEEDS = {"idea": ("text",), "song": ("song", "file"), "photo": ("file", "photo"), "track": ("file",),
          "hero": ("en", "ru", "actor", "file", "photo"), "prompt": ("text", "en", "ru"), "footage": ("file",), "item": ("item",)}
_MINI_LAYERS, _MINI_PER_LAYER = 5, 3


def digest(nodes: list, edges: list) -> dict:
    """A template in a few words for the home's cards: `mini` - its nodes by layers (longest path from the roots), each
    layer the node types in it with how many; `needs` - the types of input nodes that are still empty (what to give);
    `sample` - the input types that come with an example inside (what to replace with one's own).
    Notes and groups are not part of the picture."""
    ns = [n for n in nodes if n.get("type") not in ("note", "group") and n.get("id") is not None]
    ids = {n["id"] for n in ns}
    ins: dict = {n["id"]: [] for n in ns}
    for e in edges:
        if e.get("source") in ids and e.get("target") in ids and e["source"] != e["target"]:
            ins[e["target"]].append(e["source"])
    depth: dict = {}

    def dep(i, seen=()):
        if i in depth:
            return depth[i]
        if i in seen:   # a loop never happens in a canvas, but a hand-made file may have one
            return 0
        depth[i] = 1 + max((dep(s, seen + (i,)) for s in ins[i]), default=-1)
        return depth[i]

    for n in ns:
        dep(n["id"])
    layers: dict = {}
    for n in sorted(ns, key=lambda n: ((n.get("position") or {}).get("y", 0), (n.get("position") or {}).get("x", 0))):
        col = layers.setdefault(depth[n["id"]], {})
        col[n["type"]] = col.get(n["type"], 0) + 1
    cols = [[{"type": k, "n": v} for k, v in layers[d].items()][:_MINI_PER_LAYER] for d in sorted(layers)]
    if len(cols) > _MINI_LAYERS:
        cols = cols[:_MINI_LAYERS - 1] + cols[-1:]
    needs, sample = [], []
    for n in ns:
        k = _NEEDS.get(n["type"])
        if not k or ins[n["id"]]:
            continue
        to = sample if any((n.get("data") or {}).get(f) for f in k) else needs
        if n["type"] not in to:
            to.append(n["type"])
    return {"mini": cols, "needs": needs, "sample": [x for x in sample if x not in needs]}


GALLERY_META = BUILTIN_TEMPLATES / "meta" / "gallery.json"   # the gallery's words for the built-in ones (tags, cover, purpose, steps)
TAGS = ("story", "clip", "photo", "outfit", "beat", "series", "craft", "v2v")
SHELVES = ("graph", "piece", "hidden")   # the gallery's shelf; «hidden» is not shown there, code still finds it by id
_WRITERS = ("writer", "clip_writer", "pool_writer", "screenplay")   # nodes that make the scenes themselves: how many is up to them
_meta_cache: dict = {"mtime": None, "data": {}}


def gallery_meta() -> dict:
    """meta/gallery.json by template id (read again when the file changes); {} when it is missing or broken."""
    try:
        m = GALLERY_META.stat().st_mtime
    except OSError:
        return {}
    if _meta_cache["mtime"] != m:
        try:
            d = json.loads(GALLERY_META.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        _meta_cache.update(mtime=m, data={k: v for k, v in (d if isinstance(d, dict) else {}).items()
                                          if isinstance(v, dict) and not k.startswith("_")})
    return _meta_cache["data"]


def _lang(v, lang: str):
    """A {"ru": …, "en": …} field in the interface's language (a plain value as it is)."""
    return (v.get(lang) or v.get("ru") or v.get("en")) if isinstance(v, dict) else v


def _secs(v, default: float = 0.0) -> float:
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return default


def gallery(t: dict, meta: dict) -> dict:
    """What the templates gallery shows of a template beyond its graph: `tags`, `cover` ("idea:<id>" or ""), `purpose`
    (one line), `steps` (what it does, a list), and what the card's GPU time is made of - `scenes` (scene nodes),
    `seconds` (their length together), `pictures` (picture nodes), `writer` (a writer makes the scenes: their number is
    its own), `story_seconds` (the length the writer is asked for, 0 when not set), `models` (the picture models and
    Ref2VA it uses; the video model is the project's), `size` (nodes without notes and groups). `meta` is the template's
    entry of meta/gallery.json; a user's template may carry the same fields in its own JSON. `shelf` - one of SHELVES
    (missing: "graph"); `attach` - a piece's stand-in {"node", "type", "with"?} that the selected node takes the place of on the
    canvas (null unless the template has that node of that type)."""
    lang = i18n.ui()
    m = {**{k: t[k] for k in ("tags", "cover", "purpose", "steps", "shelf", "attach") if k in t}, **meta}
    nodes = [n for n in t.get("nodes", []) if isinstance(n, dict) and n.get("type") not in ("note", "group")]
    data = lambda n: n.get("data") if isinstance(n.get("data"), dict) else {}   # noqa: E731
    scenes = [n for n in nodes if n.get("type") == "scene"]
    writers = [n for n in nodes if n.get("type") in _WRITERS]
    models: list = []
    # the model the node names itself, else its kind (what «Настройки» draw with is each computer's own)
    _drawer = lambda d: d.get("drawer") if d.get("drawer") in ({"flux2", "flux3"} if d.get("model") == "flux2" else {"krea2", "moss", "flux2", "flux3"}) else d.get("model") or "krea2"   # noqa: E731
    for n in nodes:
        if n.get("type") == "picture" and (pm := _drawer(data(n))) not in models:
            models.append(pm)
    if any(isinstance(e, dict) and e.get("targetHandle") == "faces" for e in t.get("edges", [])) or \
            any(data(n).get("ref_photo") for n in writers):
        models.append("ref2va")
    steps = _lang(m.get("steps"), lang)
    a = m.get("attach")
    attach = {"node": a["node"], "type": a["type"]} if isinstance(a, dict) and isinstance(a.get("node"), str) and \
        any(n.get("id") == a["node"] and n.get("type") == a.get("type") for n in nodes) else None
    if attach and isinstance(a.get("with"), list):   # the stand-in's own feeders (its prompt): see lib/tplAttach.ts
        attach["with"] = [n["id"] for n in nodes if n.get("id") in a["with"] and n["id"] != a["node"]]
    return {"shelf": m.get("shelf") if m.get("shelf") in SHELVES else "graph", "attach": attach,
            "tags": [x for x in (m.get("tags") or []) if x in TAGS], "cover": str(m.get("cover") or ""),
            "purpose": str(_lang(m.get("purpose"), lang) or ""), "steps": [str(s) for s in steps] if isinstance(steps, list) else [],
            "scenes": len(scenes), "seconds": round(sum(_secs(data(n).get("seconds"), 5) or 5 for n in scenes), 1),
            "pictures": sum(n.get("type") == "picture" for n in nodes), "writer": bool(writers),
            "story_seconds": max((_secs(data(n).get("seconds")) for n in writers), default=0.0),
            "models": models, "size": len(nodes)}


def templates() -> list[dict]:
    out = []
    meta = gallery_meta()
    for d, own in ((BUILTIN_TEMPLATES, False), (USER_TEMPLATES, True)):
        if not d.exists():
            continue
        for f in sorted(d.glob("*.json")):
            if f.name.startswith("_"):
                continue
            if not own and i18n.ui() == "en" and (BUILTIN_TEMPLATES / "en" / f.name).exists():
                f = BUILTIN_TEMPLATES / "en" / f.name   # the English twin: the same graph, its texts in English
            try:
                t = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"id": ("user:" if own else "") + f.stem, "name": t.get("name") or f.stem, "about": t.get("about", ""),
                        "own": own, "order": t.get("order", 999), "saved": f.stat().st_mtime if own else None,
                        "nodes": t.get("nodes", []), "edges": t.get("edges", []),
                        **digest(t.get("nodes", []), t.get("edges", [])),
                        **gallery(t, {} if own else meta.get(f.stem, {}))})
    # the built-in ones in their order (simple to complex), then the user's, newest first
    return sorted(out, key=lambda t: (t["own"], t["order"] if not t["own"] else -(t["saved"] or 0), t["name"]))


TEMPLATE_FORMAT = "h3studio-graph-template"   # the JSON a template is saved to and loaded from
MAX_TEMPLATE_NODES = 400


def save_template(name: str, about: str, nodes: list, edges: list, replace: bool = True) -> dict:
    """A user's template into data/graph_templates. `replace=False` (a loaded JSON) never overwrites one of the same
    name: the name gets « (2)», « (3)»…"""
    USER_TEMPLATES.mkdir(parents=True, exist_ok=True)
    if len(nodes) > MAX_TEMPLATE_NODES:
        raise ValueError(i18n.L(f"Слишком большой шаблон: {len(nodes)} узлов (не больше {MAX_TEMPLATE_NODES})",
                                f"Template too big: {len(nodes)} nodes (at most {MAX_TEMPLATE_NODES})"))
    g = graph.clean({"nodes": nodes, "edges": edges})
    if not g["nodes"]:
        raise ValueError(i18n.L("В шаблоне нет ни одного узла, который знает Remiqora Video",
                                "The template has no node Remiqora Video knows"))
    # files of this project don't travel: a template keeps the structure and the texts
    for n in g["nodes"]:
        for k in ("file", "photo", "poster", "plan", "sig"):
            n["data"].pop(k, None)
    t = {"format": TEMPLATE_FORMAT, "version": 1, "name": name.strip()[:80] or i18n.L("Шаблон", "Template"), "about": about.strip()[:300],
         "nodes": g["nodes"], "edges": g["edges"]}
    slug = _slug(t["name"])
    if not replace:
        base, k = t["name"], 2
        while (USER_TEMPLATES / f"{slug}.json").exists():
            t["name"] = f"{base} ({k})"
            slug, k = _slug(t["name"]), k + 1
    (USER_TEMPLATES / f"{slug}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"id": "user:" + slug, **t, "own": True, "dropped": {"nodes": len(nodes) - len(g["nodes"]), "edges": len(edges) - len(g["edges"])}}


def delete_template(tid: str) -> None:
    if not tid.startswith("user:"):
        raise ValueError(i18n.L("Встроенный шаблон не удаляется", "A built-in template can't be deleted"))
    p = USER_TEMPLATES / f"{_slug(tid[5:])}.json"
    if p.exists():
        from .models_page import to_recycle_bin
        to_recycle_bin(p)


# ---------------------------------------------------------------------------------------------------------------
# cleaning (G5): takes not chosen, and files no node points to, into the Recycle Bin
# ---------------------------------------------------------------------------------------------------------------
_OUT_PREFIXES = ("join", "music", "montage", "v2v", "sound", "facefix", "enhance", "beat", "phone", "cover", "footage")


def cleanup(proj: dict, do: bool = False) -> dict:
    """What can go: the shots of takes that are not the chosen one, and - only when every node's key is known (no
    scene waits for an unshot start) - every file under scenes/, out/, frames/, pictures/ that no current key names.
    The storyboard this graph came from is never touched. do=True moves them to the Recycle Bin and forgets the takes.
    Kept besides: the results of the other quality (a draft and a final have other keys: switching to the draft to try
    something must not cost the final shots), and every take a «Монтаж» clip or overlay is set to (`edit.take`)."""
    g = graph.load(proj["id"])
    folder = projects.folder(proj["id"])
    c = graph.Ctx(proj, g)
    arts = graph.evaluate(c)
    other = "draft" if c.quality == "final" else "final"
    arts_other = graph.evaluate(graph.Ctx(proj, g, other))
    # the takes a montage uses: {scene node: {seed}}
    used: dict[str, set[int]] = {}
    for n in g["nodes"]:
        if n["type"] == "montage":
            ed = n["data"].get("edit") or {}
            for x in (ed.get("clips") or []) + (ed.get("overlays") or []):
                if isinstance(x, dict) and x.get("scene") and str(x.get("take") or "").lstrip("-").isdigit():
                    used.setdefault(str(x["scene"]), set()).add(int(x["take"]))
    keep, takes_gone, files, held = set(), {}, [], 0
    for n in g["nodes"]:
        for a in (arts[n["id"]], arts_other.get(n["id"])):
            if a and a.key:
                keep.add(a.key)
        if n["type"] == "scene":
            chosen = graph.seed_of(n)
            mont = used.get(n["id"], set())
            for a in (arts[n["id"]], arts_other.get(n["id"])):
                for t in (a.takes or []) if a else []:
                    if t["seed"] == chosen:
                        continue
                    if t["seed"] in mont:   # a montage clip plays this take: its shot stays, and so does the take
                        keep.add(t["key"])
                        held += a is arts[n["id"]]
                        continue
                    if t["seed"] not in takes_gone.get(n["id"], []):
                        takes_gone.setdefault(n["id"], []).append(t["seed"])
                    files += [p for p in render.shot_paths(folder / "scenes", t["key"]) if p.exists() and p not in files]
    files = [p for p in files if p.stem not in keep]   # a key some node still names (the other quality's) never goes
    # a folder's stale files only when every node writing into it knows its key (none waits for an unshot input)
    writers = {"scenes": ("scene",), "out": ("join", "montage", "beat_montage", "music", "output", "v2v", "sound", "facefix", "enhance", "footage"),
               "frames": ("frame",), "pictures": ("picture",)}
    sure = {sub: not any(arts[n["id"]].state in ("wait", "blocked") for n in g["nodes"] if n["type"] in types)
            for sub, types in writers.items()}
    known = all(sure.values())
    for sub in writers:
        d = folder / sub
        if sure[sub] and d.exists():
            for p in d.iterdir():
                # v2v_<key>.mp4 / .png / .webm / .mov: «Видео → видео» (its .mov made on a download)
                # <key>.voice.json: how alike a voice scene is to its sample (voice.py)
                # facefix_<key> / enhance_<key>.mp4 / .png / .json: «Лица», «Улучшить» (missing until 2026-10-28: their
                # results counted as stale)
                # footage_<key>.mp4 / .png: «Своё видео», the trimmed piece and its last frame
                # beat_<key>: «Бит-монтаж» (+ .json, its cuts and drop); phone_<key> / cover_<key>_<second x 100>: an
                # output's phone copy and cover (missing until 2026-12-10: the finished beat clip went to the bin)
                stem = p.name.split(".", 1)[0]
                parts = stem.split("_")
                stem = parts[1] if len(parts) > 1 and parts[0] in _OUT_PREFIXES else stem
                if p.is_file() and not p.name.startswith("_") and stem not in keep and p not in files:   # _frames.json: edit.py's
                    files.append(p)
    size = sum(p.stat().st_size for p in files if p.exists())
    if do:
        from .models_page import to_recycle_bin
        for p in files:
            if p.exists():
                to_recycle_bin(p)

        def prune(gg: dict) -> None:
            for nid, seeds in takes_gone.items():
                nn = graph.node(gg, nid)
                if nn:
                    chosen = graph.seed_of(nn)
                    nn["data"]["takes"] = [s for s in nn["data"].get("takes") or [] if int(s) not in seeds] or [chosen]
                    nn["data"]["take"] = nn["data"]["takes"].index(chosen) if chosen in nn["data"]["takes"] else 0
        graph.update(proj["id"], prune)
    return {"files": len(files), "bytes": size, "takes": sum(len(v) for v in takes_gone.values()), "all_known": known,
            "montage_takes": held,   # takes left because a «Монтаж» plays them
            "names": [p.relative_to(folder).as_posix() for p in files[:50]]}
