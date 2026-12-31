"""«Собрать граф» (the /make page): one form -> a canvas graph made of the form's inputs, like an «app» on top of a
graph. The kinds:

- story («История»), clip («Клип»): the home's own canvas (graph_io.from_home) - the idea, the heroes (Library actors,
  a photo as the hero or the first frame, the hero in words), the writer or the song + the clip writer;
- beat («Бит-клип»): the `beat-clip` template filled as the autopilot's beat clip fills it (beat_clip.build_project);
- film («Фильм»), series («Серия»): the `film` / `series-episode` / `series-cartoon` template with the idea, the
  heroes in place of the template's example ones, the length, the series' world and characters, an own screenplay;
- template («Из шаблона»): any template, its empty inputs (template_inputs) filled from `fill`.

Every kind takes the frame, the quality, the video model, the look and the LoRA (one «LoRA ролика» node for every
scene, the pictures' in the settings), as from_home does (graph_io.home_settings). What does not fit is a 400 with
the reason (the autopilot's own words where it has them), never dropped quietly. Nothing is written or drawn here."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException
from pydantic import Field

from . import autopilot, config, footage, graph, graph_io, i18n, jobs, projects
from .engine import graphs as engine_graphs

KINDS = ("story", "clip", "beat", "film", "series", "template")
SERIES_TEMPLATES = ("series-episode", "series-cartoon")
WRITERS = ("writer", "clip_writer", "pool_writer", "screenplay")   # nodes that write the scenes: «Снять» waits for them
# what a template's input expects from the form, by node type (graph_io._NEEDS says which nodes are inputs)
EXPECTS = {"idea": "text", "prompt": "text", "song": "song", "track": "song", "photo": "photo", "footage": "video", "hero": "hero", "item": "item"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


class Build(autopilot.Autopilot):
    """The form's request: the autopilot's fields (the idea, the song and its piece, the photo, the actors, the hero in
    words, the items, the look, the frame, the length, the model, the quality, the LoRA, the beat clip's hero) and:"""
    kind: str = Field("story", max_length=20)          # KINDS
    template: str = Field("", max_length=120)          # template: its id; series: series-episode (default) | series-cartoon
    name: str = Field("", max_length=120)              # the project's name ("" - from the idea / the song / the template)
    photo_role: str = Field("hero", max_length=10)     # a story's photo: hero (its face) | start (the first frame)
    script: str = Field("", max_length=20000)          # series: an own screenplay (else the writer writes it)
    world: str = Field("", max_length=2000)            # series: «Мир» of the series bible
    characters: str = Field("", max_length=2000)       # series: «Персонажи» of the series bible
    fill: dict[str, Any] = Field(default_factory=dict)  # template: input node id (the template's) -> its value
    shoot: bool = False                                # «Снять»: start shooting at once when the graph can be shot


def _bad(ru: str, en: str) -> HTTPException:
    return HTTPException(400, i18n.L(ru, en))


def _template(tid: str) -> dict:
    t = next((x for x in graph_io.templates() if x["id"] == tid), None)
    if not t:
        raise HTTPException(404, i18n.L(f"Нет такого шаблона: {tid}", f"No such template: {tid}"))
    return t


def _song_ok(sid: str) -> None:
    from . import song
    try:
        song.file_of(sid)
    except Exception as e:  # noqa: BLE001 - an unknown or broken song: said as it is
        raise _bad("Песня не найдена в библиотеке: загрузите её снова", "The song is not in the library: upload it again") from e


def _frame(name: str) -> Path:
    """A picture the page uploaded (POST /api/frames) -> its path; 400 when it is gone."""
    p = config.COMFY_INPUT / Path(str(name)).name
    if not p.is_file() or p.suffix.lower() not in IMAGE_EXT:
        raise _bad("Фото не найдено, загрузите его снова", "Photo not found, upload it again")
    return p


# ---------------------------------------------------------------------------------------------------------------
# a template's inputs: what the form draws for it
# ---------------------------------------------------------------------------------------------------------------
def optional(g: dict, n: dict) -> bool:
    """An input the graph can be shot without: a «Конструктор одежды» slot (graph.outfit_slot) or a song that is only a
    beat montage's track beside another output («Песня (по желанию)» of «Модный выход»)."""
    if n["type"] == "photo" and graph.outfit_slot(g, n["id"]):
        return True
    outs = [e for e in g["edges"] if e.get("source") == n["id"]]
    if n["type"] == "footage" and (n.get("data") or {}).get("role") not in (None, "hero"):   # a spare slot of a beat cut
        types = {x.get("id"): x.get("type") for x in g["nodes"]}
        return bool(outs) and all(types.get(e.get("target")) == "beat_montage" for e in outs)
    return n["type"] == "song" and bool(outs) and all(e.get("targetHandle") == "track" for e in outs) and \
        sum(1 for x in g["nodes"] if x.get("type") == "output") > 1


def inputs_of(nodes: list, edges: list) -> list[dict]:
    """The inputs a template asks for: its root nodes of an input type (graph_io._NEEDS: idea, prompt, song, track, photo,
    footage, item, hero - nothing wired into them, wired into something), the empty ones first, top to bottom. Each: {node (the template's id), type, title, expects (text | song |
    photo | video | item: one of the Library | hero: an actor, a photo or words), filled (it comes with an example), optional (the graph is shot without
    it), example (its text, for a text)}."""
    fed = {e.get("target") for e in edges if isinstance(e, dict)}
    used = {e.get("source") for e in edges if isinstance(e, dict)}   # a node wired into nothing (a spare one) asks for nothing
    out = []
    keys = lambda n: graph_io._NEEDS.get(n["type"], ())  # noqa: E731
    full = lambda n: any((n.get("data") or {}).get(k) for k in keys(n))  # noqa: E731
    # what must be given first, then what comes with an example; each top to bottom
    rows = sorted((n for n in nodes if isinstance(n, dict) and n.get("type") in EXPECTS and n.get("id") not in fed and n.get("id") in used),
                  key=lambda n: (full(n), (n.get("position") or {}).get("y", 0), (n.get("position") or {}).get("x", 0)))
    for n in rows:
        d = n.get("data") if isinstance(n.get("data"), dict) else {}
        out.append({"node": n["id"], "type": n["type"], "title": str(d.get("title") or graph.type_title(n["type"])),
                    "expects": EXPECTS[n["type"]], "filled": full(n), "optional": optional({"nodes": nodes, "edges": edges}, n),
                    **({"example": str(d.get("text") or "")} if EXPECTS[n["type"]] == "text" and d.get("text") else {})})
    return out


def template_inputs(tid: str) -> dict:
    t = _template(tid)
    return {"id": t["id"], "name": t["name"], "about": t.get("about", ""), "inputs": inputs_of(t["nodes"], t["edges"]),
            "writer": any(n.get("type") in WRITERS for n in t["nodes"] if isinstance(n, dict))}


# ---------------------------------------------------------------------------------------------------------------
# the kinds
# ---------------------------------------------------------------------------------------------------------------
def _story_what(req: Build) -> str:
    if req.kind == "clip":
        return "clip_hero" if req.photo or req.actors else "clip"
    if req.photo and req.photo_role == "start":
        return "story_start"
    return "story_hero" if req.photo or req.actors else "story"


def _common_checks(req: Build) -> None:
    if req.kind not in KINDS:
        raise _bad(f"Неизвестно, что снимать: {req.kind}", f"Unknown kind of video: {req.kind}")
    if req.photo_role not in ("hero", "start"):
        raise _bad(f"Неизвестная роль фото: {req.photo_role}", f"Unknown photo role: {req.photo_role}")
    if req.quality not in ("draft", "final"):
        raise _bad(f"Неизвестное качество: {req.quality}", f"Unknown quality: {req.quality}")
    if req.song:
        _song_ok(req.song)
    if req.kind != "series" and (req.script.strip() or req.world.strip() or req.characters.strip()):
        raise _bad("Свой сценарий, мир и персонажи есть только у «Серии»", "An own screenplay, world and characters are for «Episode» only")
    if req.kind != "template" and req.fill:
        raise _bad("Поля шаблона есть только у «Из шаблона»", "Template fields are for «From a template» only")
    if req.actors and req.hero_text.strip() and req.kind != "beat":
        raise _bad("Герои — актёры из Библиотеки: «Герой своими словами» к ним не добавить — уберите слова или актёров",
                   "The heroes are Library actors: «Hero in your own words» can't be added to them — remove the words or the actors")


def build_story(req: Build) -> dict:
    """«История» / «Клип»: the home's canvas (from_home), the photo and the words said when they would be left out."""
    if req.kind == "story" and req.song:
        raise _bad("История снимается без песни: уберите песню или выберите «Клип»", "A story takes no song: remove it or choose «Clip»")
    if req.kind == "clip":
        if req.photo and req.actors:   # from_home leaves the photo out quietly beside an actor; the form says it
            raise HTTPException(400, autopilot.misfit("clip_hero", True, True, req.idea, True))
        if req.hero_text.strip():
            raise _bad("В клипе герой — актёр или фото: «Герой своими словами» здесь не используется", "A clip's hero is an actor or a photo: «Hero in your own words» is not used here")
        if len(req.idea.strip()) > autopilot.IDEA_CLIP:
            raise _bad(f"Идея клипа — одна строка, до {autopilot.IDEA_CLIP} знаков", f"A clip's idea is one line, up to {autopilot.IDEA_CLIP} characters")
    req.what = _story_what(req)
    return {"project": graph_io.from_home(req)["id"]}


def build_beat(req: Build) -> dict:
    """«Бит-клип»: the `beat-clip` template, filled as the autopilot fills it (the song, the idea, the faceless hero, the
    genre, the look); 9:16 always."""
    from . import beat_clip, beat_models, hero as hero_lib, looks, song, videomodels
    from .graph_beat import GENRES
    req.what = "beat"
    if not req.song:
        raise _bad("Для бит-клипа нужна песня", "A beat clip needs a song")
    if why := autopilot.beat_misfit(req):
        raise HTTPException(400, why)
    if req.photo:
        raise _bad("В бит-клипе свой безликий герой: фото в нём не используется — уберите его или выберите клип",
                   "A beat clip has a faceless hero of its own: a photo is not used — remove it or choose a clip")
    if req.loras:
        raise _bad("LoRA ролика бит-клип пока не берёт: уберите её или выберите клип", "A beat clip does not take the video's LoRA yet: remove it or choose a clip")
    if req.hero_preset not in hero_lib.FACELESS_PRESETS:
        raise _bad(f"Неизвестный герой: {req.hero_preset}", f"Unknown hero: {req.hero_preset}")
    if req.hero_own and not req.hero_text.strip():
        raise _bad("Опишите героя: для «Своего героя» нужен текст", "Describe the hero: «Own hero» needs a text")
    if req.genre != "auto" and req.genre not in GENRES:
        raise _bad(f"Неизвестный жанр: {req.genre}", f"Unknown genre: {req.genre}")
    req.video_model = req.video_model or videomodels.default()
    if not videomodels.offered(req.video_model):
        raise _bad(f"Неизвестная модель: {req.video_model}", f"Unknown model: {req.video_model}")
    if req.video_model not in beat_models.MODELS:
        raise HTTPException(400, beat_models.refusal(req.video_model))
    req.look = looks.choose({}, looks.AUTO, req.look or looks.AUTO)["look"]
    title = req.name.strip() or (req.idea.strip().splitlines()[0][:60] if req.idea.strip() else "") or Path(song.name_of(req.song)).stem
    if len(req.idea.strip()) < 3:   # the pool writer needs an idea: the song's name stands for it (beat_clip.check)
        req.idea = i18n.L(f"Бит-клип под трек «{Path(song.name_of(req.song)).stem}»", f"A beat clip for the track «{Path(song.name_of(req.song)).stem}»")
    pid, _ = beat_clip.build_project(req, title)
    if req.pic_loras:   # the pictures' LoRA: the settings, as the home's canvas keeps them
        _, pics = graph_io.home_loras(req, req.video_model)
        if pics:
            proj = projects.load(pid)
            proj["settings"]["pic_loras"] = pics
            projects.save(proj)
    return {"project": pid}


def _from_template(t: dict, name: str, req: Build, vm: str, extra: dict) -> tuple[dict, dict]:
    """A project from a template (its node ids renamed), the frame, the quality and the settings. -> (project, ids:
    the template's node id -> the new one)."""
    from .graph_api import _fresh_ids
    g = _fresh_ids({"nodes": t["nodes"], "edges": t["edges"]})
    ids = g.pop("ids")
    proj = graph_io.new_project(name, req.aspect, "draft" if req.quality == "draft" else "final", g, extra)
    return proj, ids


def _put_loras_items(g: dict, video: list, its: list, wid: Optional[str], x: float, y: float) -> None:
    """The video's «LoRA ролика» (wired into the scenes there are now; a writer wires it into its own when it lays
    them out) and the Library items kept for the writer `wid`, under the inputs at (x, y)."""
    if video:
        lid = graph_io._id()
        g["nodes"].append({"id": lid, "type": "lora", "position": {"x": x, "y": y}, "data": graph_io.lora_node(video)})
        graph.wire_every_lora(g, [n["id"] for n in g["nodes"] if n["type"] == "scene"])
        y += 260
    for k, d in enumerate(graph_io.item_nodes(its, wid) if wid else []):
        g["nodes"].append({"id": graph_io._id(), "type": "item", "position": {"x": x, "y": y + k * 260}, "data": d})


def build_story_template(req: Build) -> dict:
    """«Фильм» / «Серия»: the template with the idea, the heroes in place of its example ones, the length; a series'
    world, characters and own screenplay. The items go to the film's writer; a series' screenplay takes none."""
    from . import actors, items
    series = req.kind == "series"
    tid = (req.template or SERIES_TEMPLATES[0]) if series else "film"
    if series and tid not in SERIES_TEMPLATES:
        raise _bad(f"Серия делается из шаблонов {', '.join(SERIES_TEMPLATES)}", f"An episode is made from the templates {', '.join(SERIES_TEMPLATES)}")
    if req.song:
        raise _bad("Фильм и серия снимаются без песни: уберите её или выберите «Клип»", "A film or an episode takes no song: remove it or choose «Clip»")
    if series and req.items:
        raise _bad("В серии предметы из Библиотеки пока не передаются сценарию: уберите их или выберите «Фильм»",
                   "An episode does not pass Library items to its screenplay yet: remove them or choose «Film»")
    if series and req.photo and req.photo_role == "start":
        raise _bad("У серии нет первого кадра по фото: сделайте фото героем или выберите «Фильм»",
                   "An episode has no first frame from a photo: make the photo the hero or choose «Film»")
    if series and not req.idea.strip() and not req.script.strip():
        raise _bad("Напишите идею серии или свой сценарий", "Write the episode's idea or your own screenplay")
    if not series and len(req.idea.strip()) < 3:
        raise _bad("Напишите идею фильма", "Write the film's idea")
    what = _story_what(req)
    # an episode from an own screenplay alone needs no idea: the checks read the screenplay's start in its place
    inp = graph_io.home_inputs(req.model_copy(update={"idea": req.idea or req.script[:200]}) if series else req, what)
    its, vm, cast, photo = inp["items"], inp["vm"], inp["cast"], inp["photo"]
    extra, video = graph_io.home_settings(req, vm)
    t = _template(tid)
    idea = req.idea.strip()
    if its:
        idea = actors.unmention(idea, [items.get(i).get("name") or "" for i in its])
    name = req.name.strip() or (idea.splitlines()[0][:60] if idea else "") or t["name"]
    proj, ids = _from_template(t, name, req, vm, extra)
    pid = proj["id"]
    folder = projects.folder(pid)
    heroes = graph_io.home_heroes(req, what, cast, photo, folder)

    def go(g: dict) -> None:
        w = next(n for n in g["nodes"] if n["type"] in ("writer", "screenplay"))
        idea_n = next((n for n in g["nodes"] if n["type"] == "idea"), None)
        if idea_n is not None and (idea or series):   # a series with an own screenplay: the example idea goes too
            idea_n["data"]["text"] = idea
        old = sorted((n for n in g["nodes"] if n["type"] == "hero"), key=lambda n: n["position"].get("y", 0))
        x0, y0 = (old[0]["position"]["x"], old[0]["position"]["y"]) if old else (0, 200)
        if heroes:   # the form's heroes take the place of the template's example ones
            gone = {n["id"] for n in old}
            g["nodes"] = [n for n in g["nodes"] if n["id"] not in gone]
            g["edges"] = [e for e in g["edges"] if e["source"] not in gone and e["target"] not in gone]
            for k, d in enumerate(heroes):
                hid = graph_io._id()
                g["nodes"].append({"id": hid, "type": "hero", "position": {"x": x0, "y": y0 + k * 260}, "data": d})
                g["edges"].append(graph_io._edge(hid, "look", w["id"], "cast"))
        n_heroes = len(heroes) or len(old)
        if req.seconds:
            w["data"]["seconds"] = int(req.seconds)
        if (req.music or "").strip() and w["type"] == "writer":
            w["data"]["music"] = req.music.strip()
        if w["type"] == "writer":
            if heroes:   # Library actors decide who is in the frame (story.check_form); else the form's choice
                w["data"]["mode"] = "auto" if cast or req.mode not in ("auto", "one", "several", "none") else req.mode
                w["data"]["ref_photo"] = bool(cast or (photo and what == "story_hero"))
            if photo and what == "story_start":
                fid = graph_io._id()
                g["nodes"].append({"id": fid, "type": "photo", "position": {"x": x0 - 340, "y": y0},
                                   "data": {"title": i18n.L("Первый кадр", "First frame"), "file": graph_io._copy_in(photo, folder, "photo"), "start_for": w["id"]}})
        else:   # the screenplay: the example script goes when the form brings its own idea or script
            if req.script.strip():
                w["data"]["text"] = req.script.strip()
            elif idea:
                w["data"]["text"] = ""
            sv = next((n for n in g["nodes"] if n["type"] == "series"), None)
            if sv is not None:
                if req.name.strip():
                    sv["data"]["title"] = req.name.strip()
                if req.world.strip():
                    sv["data"]["world"] = req.world.strip()
                if req.characters.strip():
                    sv["data"]["characters"] = req.characters.strip()
        _put_loras_items(g, video, its, w["id"] if w["type"] == "writer" else None, x0, y0 + max(1, n_heroes) * 260)
    graph.update(pid, go)
    return {"project": pid, "ids": ids}


def _fill_value(n: dict, expects: str, v: Any, folder: Path, req: Build) -> None:
    """One input of a template from the form: a text, a song of the library ({song, length, start, seconds} or its id),
    a photo (a /api/frames name), an item (its Library id), a hero ({actor} | {photo} | {text, kind}). ValueError with the reason."""
    from . import actors
    d = n["data"]
    title = d.get("title") or graph.type_title(n["type"])
    if expects == "text":
        if not isinstance(v, str):
            raise ValueError(i18n.L(f"«{title}»: нужен текст", f"«{title}»: a text is needed"))
        d["text"] = v.strip()
        for k in ("en", "ru"):   # a prompt's own translations would stand for the old text
            d.pop(k, None)
        return
    if expects == "song":
        v = {"song": v} if isinstance(v, str) else v
        if not isinstance(v, dict) or not isinstance(v.get("song"), str) or not v["song"]:
            raise ValueError(i18n.L(f"«{title}»: выберите песню", f"«{title}»: choose a song"))
        _song_ok(v["song"])
        if n["type"] == "track":   # a «Трек»: the song's file as the track, nothing else
            sd = graph_io.song_data(v["song"], folder=folder)
            d.update(file=sd["file"], name=sd["name"])
            return
        sd = graph_io.song_data(v["song"], str(v.get("length") or d.get("length") or "whole"), float(v.get("start") or 0),
                                v.get("seconds"), folder)
        if "length" not in v and d.get("length") not in (None, "whole", "best", "own"):
            sd["length"] = d["length"]   # the template's own piece («дроп») stays unless the form chose one
        d.update(sd)
        return
    if expects == "photo":
        if not isinstance(v, str) or not v:
            raise ValueError(i18n.L(f"«{title}»: нужно фото", f"«{title}»: a photo is needed"))
        d["file"] = graph_io._copy_in(_frame(v), folder, "photo")
        return
    if expects == "video":
        src = config.COMFY_INPUT / Path(str(v)).name if isinstance(v, str) and v else None
        if not src or not src.name.startswith("h3s_") or not src.is_file() or not footage.probe(src):
            raise ValueError(i18n.L(f"«{title}»: нужно видео (загрузите его снова)", f"«{title}»: a video is needed (upload it again)"))
        d.update(file=graph_io._copy_in(src, folder, "video"), name=src.name, start=0, seconds=None)
        return
    if expects == "item":
        from . import items
        if not isinstance(v, str) or not v:
            raise ValueError(i18n.L(f"«{title}»: выберите предмет", f"«{title}»: choose an item"))
        d["item"] = items.checked([v])[0]["id"]
        return
    # a hero: a Library actor, a photo, or words
    if not isinstance(v, dict):
        raise ValueError(i18n.L(f"«{title}»: нужен актёр, фото или описание", f"«{title}»: an actor, a photo or words are needed"))
    keep = {k: d[k] for k in ("title",) if d.get(k)}
    if v.get("actor"):
        a = actors.checked([v["actor"]])[0]
        n["data"] = {**keep, "title": a.get("name") or title, "actor": a["id"]}
    elif v.get("photo"):
        n["data"] = {**keep, "photo": graph_io._copy_in(_frame(v["photo"]), folder, "hero"),
                     **({"ru": str(v["text"]).strip()} if str(v.get("text") or "").strip() else {})}
    elif str(v.get("text") or "").strip():
        kind = str(v.get("kind") or "person")
        n["data"] = {**keep, "ru": str(v["text"]).strip(), **({"kind": kind} if kind in ("animal", "robot", "creature") else {})}
    else:
        raise ValueError(i18n.L(f"«{title}»: нужен актёр, фото или описание", f"«{title}»: an actor, a photo or words are needed"))


def build_template(req: Build) -> dict:
    """«Из шаблона»: the template with its inputs filled from `fill` (the template's node ids, template_inputs). An
    input left empty stays empty on the canvas; «Снять» asks for every one that has no example."""
    if not req.template:
        raise _bad("Выберите шаблон", "Choose a template")
    t = _template(req.template)
    if req.actors or req.photo or req.hero_text.strip() or req.song:
        raise _bad("У шаблона свои поля: героев, фото и песню задают в них", "A template has fields of its own: give the heroes, the photo and the song there")
    if req.aspect not in engine_graphs.ASPECTS:
        raise _bad(f"Неизвестный формат кадра: {req.aspect}", f"Unknown frame format: {req.aspect}")
    ins = {x["node"]: x for x in inputs_of(t["nodes"], t["edges"])}
    for k in req.fill:
        if k not in ins:
            raise _bad(f"В шаблоне нет такого поля: {k}", f"The template has no such field: {k}")
    writer = next((n for n in t["nodes"] if n.get("type") in ("writer", "clip_writer")), None)
    if req.items and not writer:
        raise _bad("В этом шаблоне нет сценариста — предметам из Библиотеки некуда попасть: уберите их или выберите другой шаблон",
                   "This template has no writer — the Library items have nowhere to go: remove them or choose another template")
    from . import items, videomodels
    try:
        its = [a["id"] for a in items.checked(req.items or [])]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    vm = req.video_model or videomodels.default()
    if not videomodels.offered(vm):
        raise _bad(f"Неизвестная модель: {vm}", f"Unknown model: {vm}")
    extra, video = graph_io.home_settings(req, vm)
    proj, ids = _from_template(t, req.name.strip() or t["name"], req, vm, extra)
    pid = proj["id"]
    folder = projects.folder(pid)

    def go(g: dict) -> None:
        by = {n["id"]: n for n in g["nodes"]}
        for k, v in req.fill.items():
            if v in (None, "", {}):
                continue
            _fill_value(by[ids[k]], ins[k]["expects"], v, folder, req)
        ys = [n["position"].get("y", 0) for n in g["nodes"]]
        _put_loras_items(g, video, its, ids.get(writer["id"]) if writer else None, -380, (max(ys) if ys else 0) + 300)
    try:
        graph.update(pid, go)
    except ValueError as e:
        shutil.rmtree(projects.folder(pid), ignore_errors=True)   # a half-filled canvas just made, never shot
        raise HTTPException(400, str(e)) from e
    return {"project": pid, "ids": ids}


# ---------------------------------------------------------------------------------------------------------------
# «Снять»
# ---------------------------------------------------------------------------------------------------------------
def empty_inputs(pid: str) -> list[str]:
    """The titles of the graph's input nodes that hold nothing and no example (what «Снять» cannot do without); a photo
    slot or a song that may stay empty (optional) is not one."""
    g = graph.load(pid)
    fed, used = {e["target"] for e in g["edges"]}, {e["source"] for e in g["edges"]}
    out = []
    for n in g["nodes"]:
        keys = graph_io._NEEDS.get(n["type"])
        if not keys or n["type"] not in EXPECTS or n["id"] in fed or n["id"] not in used or any((n.get("data") or {}).get(k) for k in keys):
            continue
        if optional(g, n):
            continue
        out.append(str((n.get("data") or {}).get("title") or graph.type_title(n["type"])))
    return out


def writers_left(pid: str) -> list[str]:
    """The writer nodes of the graph whose scenes are not laid out yet («Написать» / «Развернуть» come first)."""
    g = graph.load(pid)
    laid = {n["data"].get("from") for n in g["nodes"] if n["type"] in ("scene", "prompt")}
    return [str(n["data"].get("title") or graph.type_title(n["type"])) for n in g["nodes"] if n["type"] in WRITERS and n["id"] not in laid]


def word_heroes(pid: str) -> list[str]:
    """The «Герой» nodes described in words only (`ru`, no English, no actor, no photo): the writer refuses a hero
    without a look, so «Собрать граф» puts them into English (translate_heroes)."""
    return words_of(graph.load(pid))


def words_of(g: dict) -> list[str]:
    return [n["id"] for n in g["nodes"] if n["type"] == "hero" and (n["data"].get("ru") or "").strip() and not (n["data"].get("en") or "").strip()
            and not n["data"].get("actor") and not n["data"].get("photo") and not n["data"].get("wired")]


async def translate_heroes(job: jobs.Job, pid: str, ids: list[str], model_id: str) -> dict:
    """The queue's job for the heroes in words: each one's Russian look -> its English look and outfit
    (writer.translate_look, as the canvas's «Перевести на английский»), written into the node (rev + 1)."""
    from .llm import writer
    prog = job.progress
    prog.update(stage="llm", nodes={i: {"status": "queued", "type": "hero"} for i in ids})
    done = {}
    for i in ids:
        n = graph.node(graph.load(pid), i)
        if not n:
            prog["nodes"][i]["status"] = "skipped"
            continue
        d = n["data"]
        prog["nodes"][i]["status"] = "running"
        try:
            r = await writer.translate_look(d["ru"], d.get("gender") or "", d.get("age") or None, model_id, d.get("kind") or "person")
        except Exception as e:  # noqa: BLE001 - said on the node; the other heroes go on
            prog["nodes"][i].update(status="error", error=str(e) or type(e).__name__)
            continue
        done[i] = {"en": r["en"], **({"outfit_en": r["outfit_en"]} if r.get("outfit_en") and not d.get("outfit_en") else {})}
        prog["nodes"][i]["status"] = "done"

    def put(g: dict) -> None:
        for nid, data in done.items():
            if (nn := graph.node(g, nid)) and not (nn["data"].get("en") or "").strip():
                nn["data"].update(data)
    if done:
        graph.update(pid, put)
    prog["stage"] = "done"
    return {"done": list(done)}


def _hero_job(pid: str, model: Optional[str]) -> dict:
    """{hero_job} - the heroes in words put into English in the queue (a «graph-llm» job: the canvas reloads when it
    ends), or {hero_error} when no text model can do it (the canvas is made anyway; its own button is there)."""
    ids = word_heroes(pid)
    if not ids:
        return {}
    from .llm import client as llm
    try:
        m = llm.find(model)
    except llm.LLMError as e:
        return {"hero_error": str(e)}
    return {"hero_job": jobs.submit_task("graph-llm", {"project": pid, "ids": ids, "model": m.id, "model_name": m.name},
                                         lambda job: translate_heroes(job, pid, ids, m.id), estimate=20 * len(ids)).public()}


def build(req: Build) -> dict:
    """The form -> a graph project: {project, ids?, hero_job? | hero_error?}; with `shoot` also {job} (the queue job of «Снять всё»), or {job: None,
    run_error} when it cannot start: a writer has to write and lay out the scenes first (that is the canvas's work,
    one button at a time), or the engine said no. An input «Снять» needs and the form left empty is a 400, and the canvas
    just made goes."""
    _common_checks(req)
    if req.kind in ("story", "clip"):
        out = build_story(req)
    elif req.kind == "beat":
        out = build_beat(req)
    elif req.kind in ("film", "series"):
        out = build_story_template(req)
    else:
        out = build_template(req)
    # a hero in words has no English look yet: put into English now («Собрать граф» was pressed - the one LLM call of
    # the form), else «Написать» on the canvas refuses «герой без внешности»
    out.update(_hero_job(out["project"], req.model))
    if not req.shoot:
        return out
    pid = out["project"]
    out["job"] = None
    if (left := writers_left(pid)):
        out["run_error"] = i18n.L(f"Сначала сценарий: на холсте нажмите «Сделать ролик» — он напишет его и снимет. По шагам: «Написать» и «Развернуть» у узла «{left[0]}», потом «Снять всё»",
                                  f"The script comes first: on the canvas press «Make the video» — it writes the script and shoots it. Step by step: «Write» and «Expand» on «{left[0]}», then «Shoot all»")
        return out
    if (empty := empty_inputs(pid)):
        shutil.rmtree(projects.folder(pid), ignore_errors=True)
        raise _bad("Не хватает: " + ", ".join(f"«{x}»" for x in empty), "Missing: " + ", ".join(f"«{x}»" for x in empty))
    from .graph_api import RunRequest, nodes_run
    try:
        out["job"] = nodes_run(pid, RunRequest())
    except HTTPException as e:
        out["run_error"] = e.detail
    return out
