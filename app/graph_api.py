"""The graph's HTTP side (phase 9): a graph project's canvas, its state, its runs, its LLM nodes, files, templates,
cleaning, and the ways between a storyboard and a graph. graph.py and graph_io.py do the work."""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from . import autopilot, config, edit, footage, graph, graph_build, graph_io, graph_make, i18n, jobs, picture, projects, settings, videomodels
from .engine import graphs
from .engine.comfy import COMFY
from .llm import client as llm

router = APIRouter()
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".webm"}


def _project(pid: str, kind: Optional[str] = "graph") -> dict:
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    if kind == "graph" and proj.get("type") != "graph":
        raise HTTPException(400, i18n.L("Это раскадровка, а не граф", "This is a storyboard, not a graph"))
    return proj


def _busy(pid: str) -> bool:
    return any(j.status in ("queued", "running") and j.params.get("project") == pid for j in jobs.JOBS.values())


@router.get("/api/graph/types")
def graph_types():
    return {"types": graph.public_types(), "drawers": picture.drawers(), "length": graph.LENGTH_S}


class NewGraph(BaseModel):
    name: str = Field("", max_length=120)
    aspect: str = ""                 # "": the own default («Настройки» -> «По умолчанию»), else 16:9
    template: Optional[str] = None
    video_model: str = ""            # phase 10 ("": the default one): which model shoots its scenes


@router.post("/api/graphs")
def new_graph(req: NewGraph):
    own = settings.defaults()
    req.aspect = req.aspect or own["aspect"] or "16:9"
    if req.aspect not in graphs.ASPECTS:
        raise HTTPException(400, i18n.L(f"Неизвестный формат кадра: {req.aspect}", f"Unknown frame format: {req.aspect}"))
    g, ids = None, {}
    if req.template:
        t = next((x for x in graph_io.templates() if x["id"] == req.template), None)
        if not t:
            raise HTTPException(404, i18n.L("Нет такого шаблона", "No such template"))
        g = _fresh_ids({"nodes": t["nodes"], "edges": t["edges"]})
        ids = g.pop("ids")
    proj = graph_io.new_project(req.name or i18n.L("Граф", "Graph"), req.aspect, own["quality"] or "draft", g=g)
    vm = videomodels.pick(req.video_model)
    if videomodels.offered(vm) and vm != "h3":
        proj["settings"]["video_model"] = vm
    # «Стиль проекта»: a new graph's writer reads a delivery and a look («Решит сценарист» until chosen), not a mood
    proj["settings"].update(delivery="auto", look="auto", look_own="")
    projects.save(proj)
    # the template's node ids are renamed in the new graph (two canvases from one template must not share ids): `ids`
    # maps the template's id -> the new one, for a script that knew the template's nodes
    return {"project": proj["id"], **({"ids": ids} if ids else {})}


class FromTemplate(NewGraph):
    photos: dict[str, str] = Field(default_factory=dict)   # the template's photo nodes: title (either language) or person/outfit/place -> a name from /api/frames
    shoot: bool = False              # start shooting at once, as «Снять всё» does


@router.post("/api/graphs/from-template")
def new_graph_from_template(req: FromTemplate):
    """A canvas from a template with its photos already put in - the home's «без графа» path for «Человек, одежда, место»
    (template id `outfit-place`). `photos` maps a photo node to a name the home's photo chip got from POST /api/frames;
    a node is named by its title (Russian or English: «Человек» / «Person», «Одежда» / «Outfit», «Место» / «Place») or by
    `person` / `outfit` / `place` (the template's photo nodes top to bottom). With `shoot` true the graph is shot at
    once by the same route as «Снять всё» (POST /api/projects/{pid}/nodes/run, the project's quality); the answer is
    `{project, ids, job}` - `ids` maps the template's node ids to the new graph's (they are renamed: a script that
    knew a template's ids reads them here, never assumes them), `job` is the queue job, or null with `run_error` when
    shooting could not start (the canvas is made anyway). Example: {"template": "outfit-place", "aspect": "9:16", "photos": {"person": "h3s_a1.png",
    "outfit": "h3s_b2.jpg", "place": "h3s_c3.png"}, "shoot": true}."""
    if not req.template:
        raise HTTPException(400, i18n.L("Нужен шаблон", "A template is needed"))
    files = {}
    for k, v in req.photos.items():
        src = config.COMFY_INPUT / Path(v).name
        if not src.is_file() or src.suffix.lower() not in IMAGE_EXT:
            raise HTTPException(400, i18n.L(f"Фото не найдено, загрузите его снова: {k}", f"Photo not found, upload it again: {k}"))
        files[k] = src
    made = new_graph(req)
    pid = made["project"]
    try:
        graph_io.fill_photos(pid, files, graph_io.photo_titles(req.template, made.get("ids", {})))
        if req.shoot and (empty := graph_io.empty_photos(pid)):
            raise ValueError(i18n.L("Не хватает фото: " + ", ".join(empty), "Photos missing: " + ", ".join(empty)))
    except ValueError as e:
        shutil.rmtree(projects.folder(pid), ignore_errors=True)   # nothing useful to keep: a half-filled canvas just made, never shot
        raise HTTPException(400, str(e)) from e
    out = {"project": pid, "ids": made.get("ids", {}), "job": None}
    if req.shoot:
        try:
            out["job"] = nodes_run(pid, RunRequest())
        except HTTPException as e:
            out["run_error"] = e.detail
    return out


@router.post("/api/graphs/from-home")
def new_graph_from_home(req: autopilot.Autopilot):
    """«Открыть на холсте» of the home: a graph with everything the home had - the idea, the actors and the photo as
    heroes, the song and its piece, the look, the frame, the length, the model, the quality, the LoRA (graph_io.from_home).
    The same request «Сделать ролик» sends."""
    return {"project": graph_io.from_home(req)["id"]}


@router.post("/api/graphs/build")
def new_graph_built(req: graph_build.Build):
    """«Собрать граф» / «Снять» of the /make page: one form -> a graph project (graph_build.build). `kind`: story | clip |
    beat | film | series | template; the autopilot's fields (idea, song and its piece, photo + `photo_role`, actors,
    hero_text, items, look, aspect, seconds, video_model, quality, loras, pic_loras, the beat hero), and `template` +
    `fill` ({the template's input node id: value}, GET /api/graph/templates/{tid}/inputs) for a template, `script` /
    `world` / `characters` for a series. -> {project, ids?}; with `shoot`: also {job} or {job: null, run_error} (a
    writer's graph is written and laid out on the canvas first). A misfit is a 400 with the reason."""
    return graph_build.build(req)


@router.get("/api/graph/templates/{tid}/inputs")
def template_inputs(tid: str):
    """What a template asks for (graph_build.template_inputs): its input nodes - id, type, title, what is expected (text,
    song, photo, hero), whether it comes with an example, whether it may stay empty - and whether a writer is in it."""
    return graph_build.template_inputs(tid)


def _fresh_ids(g: dict) -> dict:
    ids = {n["id"]: uuid.uuid4().hex[:8] for n in g["nodes"]}
    nodes = [{**n, "id": ids[n["id"]], "data": _remap(dict(n.get("data") or {}), ids)} for n in g["nodes"]]
    edges = [{**e, "id": uuid.uuid4().hex[:8], "source": ids.get(e["source"]), "target": ids.get(e["target"])}
             for e in g["edges"] if e["source"] in ids and e["target"] in ids]
    return {"rev": 0, "nodes": nodes, "edges": edges, "ids": ids}


def _remap(d: dict, ids: dict) -> dict:
    """A template node's data with the node ids it names renamed as the nodes are (lib/graphDoc.ts insert does the same on
    the canvas): a join's `order`, a writer's own nodes (`from`), a first frame / an item kept for a writer (`start_for`,
    `items_for`), a montage's clips, scenes taken out, overlays and scene colours (a user's template keeps its montage)."""
    if isinstance(d.get("order"), list):
        d["order"] = [ids.get(x, x) for x in d["order"] if isinstance(x, str)]
    for k in ("from", "start_for", "items_for"):   # «from»: a template's montage of its writer («Кино»)
        if isinstance(d.get(k), str) and d[k] in ids:
            d[k] = ids[d[k]]
    ed = d.get("edit")
    if isinstance(ed, dict):
        ed = dict(ed)
        for k in ("clips", "overlays"):
            if isinstance(ed.get(k), list):
                ed[k] = [{**x, "scene": ids.get(x.get("scene"), x.get("scene"))} if isinstance(x, dict) and isinstance(x.get("scene"), str) else x
                         for x in ed[k]]
        if isinstance(ed.get("off"), list):
            ed["off"] = [ids.get(x, x) if isinstance(x, str) else x for x in ed["off"]]
        if isinstance(ed.get("scene_colors"), dict):
            ed["scene_colors"] = {ids.get(k, k): v for k, v in ed["scene_colors"].items()}
        d["edit"] = ed
    return d


@router.get("/api/projects/{pid}/nodes")
def get_nodes(pid: str):
    _project(pid)
    return graph.load(pid)


class GraphDoc(BaseModel):
    rev: Optional[int] = None
    nodes: list[dict] = []
    edges: list[dict] = []
    view: Optional[dict] = None      # the editor's look of the links (graph.clean keeps what it knows)


@router.put("/api/projects/{pid}/nodes")
def put_nodes(pid: str, body: GraphDoc):
    _project(pid)
    try:
        return graph.save(pid, body.model_dump(), body.rev)
    except graph.Conflict:
        raise HTTPException(409, {"message": i18n.L("Граф изменился на сервере", "The graph changed on the server"), "graph": graph.load(pid)})


@router.get("/api/projects/{pid}/nodes/state")
def nodes_state(pid: str, quality: Optional[str] = None):
    proj = _project(pid)
    if quality and quality not in graphs.QUALITY_MP:
        raise HTTPException(400, i18n.L(f"Неизвестное качество: {quality}", f"Unknown quality: {quality}"))
    g = graph.load(pid)
    st = graph.state(proj, g, quality)
    graph_make.put_errors(proj, g, st["nodes"])
    return {**st, "make": graph_make.status(proj, g, quality, st["seconds"])}   # «Сделать ролик»: what it does next


def _quality(proj: dict, quality: Optional[str]) -> str:
    """The quality to shoot at: the asked one (checked, and the project's from now on), else the project's."""
    q = quality or proj["settings"].get("quality", "draft")
    if q not in graphs.QUALITY_MP:
        raise HTTPException(400, i18n.L(f"Неизвестное качество: {q}", f"Unknown quality: {q}"))
    if q != proj["settings"].get("quality"):
        proj["settings"]["quality"] = q
        projects.save(proj)
    return q


def _free(pid: str) -> None:
    """A 409 while a job works on this graph (its shooting or its writers). Under jobs.submitting(pid)."""
    if any(j.status in ("queued", "running") and j.kind in ("graph", "graph-llm") and j.params.get("project") == pid for j in jobs.JOBS.values()):
        raise HTTPException(409, i18n.L("Этот граф уже в работе: дождитесь его задачи", "This graph is already being worked on: wait for its job"))


class RunRequest(BaseModel):
    targets: list[str] = []          # empty: every output
    quality: Optional[str] = None


GPU_TYPES = {"picture", "scene", "v2v", "facefix"}   # the rest of what a graph makes is ffmpeg's


def _check_engine(g: dict, targets: list[str]) -> None:
    """The engine and its weights must be there - unless nothing on the way to the targets needs them («Свои кадры в бит»:
    own videos cut on the CPU). A writer brings scenes later: it needs them too."""
    by = {n["id"]: n for n in g["nodes"]}
    want, todo = set(), [t for t in (targets or graph.outputs_of(g)) if t in by]
    while todo:
        x = todo.pop()
        if x not in want:
            want.add(x)
            todo += [e["source"] for e in g["edges"] if e["target"] == x and e["source"] in by]
    kinds = {by[x]["type"] for x in want}
    writers = not targets and any(n["type"] in graph_make.WRITERS for n in g["nodes"])
    if (not want or writers or kinds & GPU_TYPES) and (issues := COMFY.problems()):
        raise HTTPException(400, "; ".join(issues))


@router.post("/api/projects/{pid}/nodes/run")
def nodes_run(pid: str, req: RunRequest):
    """«Снять всё» / «Снять до сюда»: one queue job; the LLM nodes are not part of it."""
    with jobs.submitting(pid):
        return _nodes_run(pid, req)


def _nodes_run(pid: str, req: RunRequest) -> dict:
    proj = _project(pid)
    _check_engine(graph.load(pid), req.targets)
    if any(j.status in ("queued", "running") and j.kind == "graph" and j.params.get("project") == pid for j in jobs.JOBS.values()):
        raise HTTPException(409, i18n.L("Этот граф уже снимается", "This graph is already being shot"))
    q = _quality(proj, req.quality)
    st = graph.state(proj, graph.load(pid), q, req.targets)
    return jobs.submit_task("graph", {"project": pid, "quality": q, "targets": req.targets, "scenes": st["to_shoot"],
                                      "model": videomodels.of(proj["settings"]).short},
                            lambda job: graph.run(job, pid, req.targets or None, q), estimate=st["seconds"] + 10).public()


class MakeRequest(BaseModel):
    quality: Optional[str] = None
    model: Optional[str] = None      # the writer model ("" - the one of «Настройки»)
    plan: str = "ask"                # a plan older than the idea, or newer than its scenes: ask (a 409 with `ask`) | redo | keep


@router.post("/api/projects/{pid}/nodes/make")
def nodes_make(pid: str, req: MakeRequest):
    """«Сделать ролик» / «Продолжить» (graph_make.make): the writers, their scenes, the pictures, the video - one queue
    job from what is really left, up to the next stop."""
    with jobs.submitting(pid):
        return _nodes_make(pid, req)


def _nodes_make(pid: str, req: MakeRequest) -> dict:
    proj = _project(pid)
    if req.plan not in ("ask", "redo", "keep"):
        raise HTTPException(400, i18n.L("Неизвестный выбор", "Unknown choice"))
    _free(pid)
    g = graph.load(pid)
    _check_engine(g, [])
    c, left = graph_make.look(proj, g, req.quality)
    if left["ask"] and req.plan == "ask":
        raise HTTPException(409, {"message": graph_make.ask_text(left["ask"]), "ask": left["ask"]})
    if left["next"] == "none":
        raise HTTPException(400, i18n.L("Нечего снимать: нет ни сценариста, ни узла «Выход»", "Nothing to shoot: there is no writer and no «Output» node"))
    q = _quality(proj, req.quality)
    if req.plan == "redo":
        graph_make.redo(c, left)
    todo = [c.by[i] for i in graph_make.llm_nodes(left)]
    m = _writer_model(c, todo, req.model) if todo else None
    st = graph.state(proj, g, q)
    secs = graph_make.ahead(c, left, graph_make.stops_of(proj), st["seconds"], m.name if m else "")
    return jobs.submit_task("graph", {"project": pid, "quality": q, "targets": [], "scenes": st["to_shoot"], "make": True,
                                      "model": videomodels.of(proj["settings"]).short},
                            lambda job: graph_make.make(job, pid, q, m.id if m else req.model, req.plan), estimate=(secs or 60) + 10).public()


class MakeStops(BaseModel):
    script: Optional[bool] = None
    frames: Optional[bool] = None


@router.put("/api/projects/{pid}/nodes/make")
def nodes_make_stops(pid: str, req: MakeStops):
    """The two stops of «Сделать ролик», remembered by the project. -> the button's state."""
    _project(pid)
    graph_make.set_stops(pid, req.model_dump())
    return nodes_state(pid)["make"]


def _writer_model(c: "graph.Ctx", todo: list[dict], model: Optional[str]) -> "llm.LlmModel":
    """The writer model for these LLM nodes; a 400 when there is none, or it sees no pictures and a node needs that."""
    try:
        m = llm.find(model)
    except llm.LLMError as e:
        raise HTTPException(400, str(e)) from e
    photos = any(n["type"] == "clip_writer" and (h := graph.clip_writer_inputs(c, n)[2]) and h["data"].get("photo") for n in todo)
    described = any(n["type"] == "hero" and (n["data"].get("photo") or n["data"].get("wired") or not (n["data"].get("ru") or "").strip()) for n in todo)
    if (photos or described) and not m.mmproj:   # the clip writer reads the hero's photo
        raise HTTPException(400, i18n.L(f"Модель {m.name} не видит картинок: выберите другую в шапке",
                                          f"Model {m.name} can't see pictures: choose another one in the header"))
    return m


class LlmRequest(BaseModel):
    ids: list[str]
    model: Optional[str] = None
    action: str = "write"            # «Сценарий»: write («Написать сценарий») | recap («Добавить в "Ранее"») | expand (translate, then «Развернуть в шоты»)


@router.post("/api/projects/{pid}/nodes/llm")
def nodes_llm(pid: str, req: LlmRequest):
    """«Написать» / «Описать по фото» / «Придумать реплики» / «Переписать устаревшие»: the LLM nodes, one model load
    for all."""
    with jobs.submitting(pid):
        return _nodes_llm(pid, req)


def _nodes_llm(pid: str, req: LlmRequest) -> dict:
    _project(pid)
    g = graph.load(pid)
    todo = [graph.node(g, i) for i in req.ids if graph.node(g, i) and graph.node(g, i)["type"] in graph.LLM_BUTTONS]
    if not todo:
        raise HTTPException(400, i18n.L("Нет узлов сценариста, героя или промта", "No writer, hero or prompt nodes"))
    if req.action not in ("write", "recap", "expand"):
        raise HTTPException(400, i18n.L("Неизвестное действие", "Unknown action"))
    _free(pid)
    c = graph.Ctx(projects.load(pid), g)
    m = _writer_model(c, todo, req.model)
    return jobs.submit_task("graph-llm", {"project": pid, "ids": [n["id"] for n in todo], "model": m.id},
                            lambda job: graph.run_llm(job, pid, [n["id"] for n in todo], m.id, req.action),
                            estimate=graph_make.llm_seconds(c, todo, m.name)).public()


def _expand_job(pid: str, nid: str, edited: str = "keep") -> dict:
    """«Развернуть в шоты» of a screenplay that needs translating: the same job as «Написать сценарий» (one model load)."""
    m = llm.find(None)
    with jobs.submitting(pid):
        _free(pid)
        return {"job": jobs.submit_task("graph-llm", {"project": pid, "ids": [nid], "model": m.id},
                                        lambda job: graph.run_llm(job, pid, [nid], m.id, "expand", edited), estimate=40).public()}


class ExpandRequest(BaseModel):
    node: str
    edited: str = "ask"              # «Сценарист клипа»: nodes the user changed since - ask | keep | replace


@router.post("/api/projects/{pid}/nodes/expand")
def nodes_expand(pid: str, req: ExpandRequest):
    _project(pid)
    if req.edited not in ("ask", "keep", "replace"):
        raise HTTPException(400, i18n.L("Неизвестный выбор", "Unknown choice"))
    w = graph.node(graph.load(pid), req.node)
    if w and w["type"] == "screenplay" and graph.screenplay_missing(pid, req.node):
        # Russian places / actions without English: the studio's writer translates them first - an LLM job that expands
        # when it is done (no LLM at all: expand now, the prompts say «проверь перевод»)
        try:
            if req.edited == "ask":   # shots the user changed: the page asks before the job runs, not after
                names = graph.screenplay_edited(pid, req.node)
                if names:
                    raise graph.Edited(names)
            return _expand_job(pid, req.node, req.edited)
        except llm.LLMError:
            pass
        except graph.Edited as e:
            raise HTTPException(409, {"message": i18n.L("Эти узлы вы меняли после «Развернуть в шоты»", "You changed these nodes after «Expand into shots»"),
                                      "edited": e.names}) from e
    try:
        return graph.expand(pid, req.node, req.edited)
    except graph.Edited as e:   # the page asks: keep the user's changes or make those nodes again
        raise HTTPException(409, {"message": i18n.L("Эти узлы вы меняли после «Развернуть в сцены»", "You changed these nodes after «Expand into scenes»"),
                                  "edited": e.names}) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/projects/{pid}/nodes/{nid}/srt")
def nodes_srt(pid: str, nid: str, names: bool = False):
    """«Экспорт .srt» of a «Сценарий»: the lines' subtitles timed by the shots in order."""
    _project(pid)
    try:
        text = graph.screenplay_srt(pid, nid, names)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return Response(text, media_type="application/x-subrip; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="screenplay.srt"'})


class SongPick(BaseModel):
    song: str = Field(..., max_length=40)


@router.post("/api/projects/{pid}/nodes/song")
def nodes_song(pid: str, body: SongPick):
    """A «Песня» node's song: one of the song library (uploaded by POST /api/songs: stored once, its bars and parts
    found), copied into the project as the track the scenes and the «Склейка по тактам» take. -> {file, name, ...}."""
    from . import song
    _project(pid)
    try:
        src = song.file_of(body.song)
        info = song.public(body.song)
    except Exception as e:  # noqa: BLE001 - an unknown or broken song: said as it is
        raise HTTPException(404, str(e)) from e
    name = f"song_{body.song}{src.suffix.lower()}"
    dest = projects.folder(pid) / name
    if not dest.exists():
        shutil.copyfile(src, dest)
    return {"file": name, "name": info["name"], "duration": round(info["duration"], 2), "bpm": info["bpm"],
            "recognised": info["recognised"], "lines": len(info["lines"])}


def _save_video(folder: Path, file: UploadFile, ext: str) -> dict:
    """The upload of «Своё видео» (footage.receive: the size limit, the probe). A picture of its first frame goes next
    to it, for the node's card."""
    stem = f"video_{uuid.uuid4().hex[:8]}"
    dest = folder / f"{stem}{ext}"
    try:
        info = footage.receive(file.file, dest)
    except footage.Refused as e:
        raise HTTPException(e.status, str(e)) from e
    poster = folder / f"{stem}.jpg"
    return {"file": dest.name, "name": Path(file.filename or dest.name).name,
            "poster": poster.name if footage.first_frame(dest, poster) else None, "seconds": round(info["seconds"], 2)}


@router.post("/api/projects/{pid}/nodes/upload")
async def nodes_upload(pid: str, file: UploadFile, kind: str = "image"):
    """A photo (Фото, Герой), a track (Трек) or a video (Своё видео) into the project; the node keeps its name."""
    _project(pid)
    ext = Path(file.filename or "").suffix.lower()
    if kind not in ("image", "audio", "video"):
        raise HTTPException(400, i18n.L("Неизвестный вид файла", "Unknown kind of file"))
    allowed = {"image": IMAGE_EXT, "audio": AUDIO_EXT, "video": footage.EXT}[kind]
    if ext not in allowed:
        raise HTTPException(400, {"image": i18n.L("Нужна картинка: png, jpg или webp", "A picture is needed: png, jpg or webp"),
                                  "audio": i18n.L("Нужен звук: mp3, wav, m4a, flac или ogg", "A sound is needed: mp3, wav, m4a, flac or ogg"),
                                  "video": i18n.L("Нужно видео: mp4, mov, webm или mkv", "A video is needed: mp4, mov, webm or mkv")}[kind])
    if kind == "video":
        return await asyncio.to_thread(_save_video, projects.folder(pid), file, ext)
    name = f"{'img' if kind == 'image' else 'audio'}_{uuid.uuid4().hex[:8]}{ext}"
    dest = projects.folder(pid) / name
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    if ext == ".webm":   # a voice recorded in the browser (Opus): kept as WAV, which every reader takes
        wav = dest.with_suffix(".wav")
        r = await asyncio.to_thread(subprocess.run, [config.FFMPEG, "-y", "-v", "error", "-i", str(dest), "-ac", "1", "-ar", "48000", str(wav)],
                                    capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        dest.unlink(missing_ok=True)
        if r.returncode:
            raise HTTPException(400, i18n.L("Запись не читается: ", "The recording can't be read: ") + (r.stderr or "").strip()[-300:])
        name = wav.name
    return {"file": name, "name": Path(file.filename or name).name}


@router.get("/api/projects/{pid}/nodes/cleanup")
def cleanup_preview(pid: str):
    return graph_io.cleanup(_project(pid))


@router.post("/api/projects/{pid}/nodes/cleanup")
def cleanup_do(pid: str):
    proj = _project(pid)
    if _busy(pid):
        raise HTTPException(409, i18n.L("Граф сейчас снимается", "The graph is being shot now"))
    return graph_io.cleanup(proj, do=True)


@router.post("/api/projects/{pid}/to-graph")
def to_graph(pid: str):
    """«Копия — проект-граф»: a new graph project from this storyboard (the storyboard stays as it is)."""
    src = _project(pid, kind=None)
    if src.get("type") == "graph":
        raise HTTPException(400, i18n.L("Это уже граф", "This is already a graph"))
    try:
        return {"project": graph_io.from_storyboard(src)["id"]}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/projects/{pid}/to-storyboard")
def to_storyboard(pid: str):
    """«Собрать раскадровку»: a new storyboard from a linear graph."""
    proj = _project(pid)
    try:
        return {"project": graph_io.to_storyboard(proj)["id"]}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ---------- a «Монтаж» node's montage: the same editor as a storyboard's, its montage kept in the node ----------
def _montage_view(proj: dict, nid: str) -> dict:
    g = graph.load(proj["id"])
    n = graph.node(g, nid)
    if not n or n["type"] != "montage":
        raise HTTPException(404, i18n.L("Нет такого узла «Монтаж»", "No such «Montage» node"))
    c = graph.Ctx(proj, g)
    ed = graph.montage_of(c, nid)
    a = graph.evaluate_node(c, nid)
    sig = edit.signature(ed)
    to_shoot = sum(1 for s, _ in c.inputs(nid, "clips") if graph.evaluate_node(c, s).state != "ready")
    return {**ed, "quality": c.quality, "width": c.w, "height": c.h, "fps": edit.FPS, "sig": sig,
            "built_sig": sig if a.state == "ready" else None, "built": a.state == "ready", "to_shoot": to_shoot,
            "track": graph.montage_track_view(c, nid, ed), "kind": "graph", "node": nid, "title": n["data"].get("title") or i18n.L("Монтаж", "Montage"), "rev": g.get("rev", 0),
            "state": a.state, "error": a.error}


@router.get("/api/projects/{pid}/nodes/{nid}/edit")
def node_edit(pid: str, nid: str):
    return _montage_view(_project(pid), nid)


class MontageBody(BaseModel):
    clips: list[dict]
    off: list[str] = []
    sounds: list[dict] = []
    overlays: list[dict] = []
    duck: float = 0
    grade: Optional[str] = None
    lut: Optional[str] = None
    match: bool = False
    color: Optional[dict] = None
    scene_colors: dict[str, dict] = {}
    lut_mix: float = 1               # how much of the LUT (edit.look_of)
    vignette: float = 0
    grain: float = 0
    captions: Optional[dict] = None  # the words on screen (captions.py)


@router.put("/api/projects/{pid}/nodes/{nid}/edit")
def node_edit_put(pid: str, nid: str, body: MontageBody):
    proj = _project(pid)
    _montage_view(proj, nid)   # the node is there and is a «Монтаж»

    def put(g: dict) -> None:
        n = graph.node(g, nid)
        if n:
            n["data"]["edit"] = edit.stored(body.model_dump())
    graph.update(pid, put)
    return _montage_view(proj, nid)


@router.delete("/api/projects/{pid}/nodes/{nid}/edit")
def node_edit_reset(pid: str, nid: str):
    """«Как на входе»: the clips as they come in, whole, joined like «Склейка» joins them."""
    proj = _project(pid)
    _montage_view(proj, nid)
    graph.update(pid, lambda g: (graph.node(g, nid) or {"data": {}})["data"].pop("edit", None))
    return _montage_view(proj, nid)


@router.get("/api/graph/templates")
def list_templates():
    return graph_io.templates()


class TemplateBody(BaseModel):
    name: str = Field(..., max_length=200)
    about: str = Field("", max_length=1000)
    nodes: list[dict]
    edges: list[dict] = []
    replace: bool = True          # False: a loaded JSON - a name already taken gets « (2)»


@router.post("/api/graph/templates")
def save_template(body: TemplateBody):
    """«Сохранить выделенное как шаблон» and «Загрузить из JSON»: the nodes are checked like a saved graph (known
    types, links only between ports of one type); what does not fit is dropped and counted in the answer."""
    if not body.nodes:
        raise HTTPException(400, i18n.L("Шаблон пустой: выделите узлы", "The template is empty: select nodes"))
    try:
        return graph_io.save_template(body.name, body.about, body.nodes, body.edges, body.replace)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/api/graph/templates/{tid}")
def delete_template(tid: str):
    try:
        graph_io.delete_template(tid)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}
