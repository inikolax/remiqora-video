"""«Раскадровка перед съёмкой» (#/p/<id>/storyboard): every start frame on one screen BEFORE the shooting, marked, with
the time the shooting takes and one button that starts it. («Просмотр», app/review.py, is the same for shot scenes.)

What the owner decides lives in the project's folder in its own file, storyboard.json - never in project.json, which a
running job writes and whose fields enter the shots' cache keys:
  {"version": 1,
   "scenes": {<scene id>: {"mark": "keep"|"redraw"|"words"|"drop", "note": <the wish of «словами»>, "frame": <start_photo>}},
   "offers": {<scene id>: {"items": [{"file", "face", "ok", "update": <what goes on the scene>}], "done": bool, "at"}}}
«Оставить» and «Другой кадр» are about one picture: they hold only while the scene starts from `frame`.

A mark starts nothing. «Применить» (the page) takes the dropped scenes out by the board's own way, sends the wishes to
the writer (POST …/rewrite) and then POST …/storyboard/apply draws: a scene without a frame by the usual job (POST
…/frames), a scene that has one gets an offer - pictures of other seeds beside it, its own frame stays until another is
taken. The shooting is the project's own (POST …/render, or the autopilot's «Продолжить» when it waits here).

The numbers are render.preview's, frames.estimate's and timings': nothing is estimated here anew. The remarks are
counts over the plan and the checks already stored with the frames, no model is asked.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
import re
import tempfile
import time
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field

from . import autopilot, config, flow, frames, fsio, i18n, jobs, picture, proc, projects, render, sheet, shotcheck, timings, videomodels
from .engine import graphs
from .engine.comfy import EngineError
from .planner import check, prompts

router = APIRouter()

FILE = "storyboard.json"
NOTE_LEN = 500
MAX_OFFER = 3
# what a start frame puts on its scene: swapped whole when another picture of the offer is taken
FRAME_KEYS = ("start_photo", "start_en", "framing", "frame", "start_photo_src", "start_ext")


def _lock(pid: str):
    return fsio.lock("storyboard:" + pid)


def _project(pid: str) -> dict:
    try:
        proj = projects.load(pid)
    except projects.NotFound:
        raise HTTPException(404, i18n.L("Ролик не найден", "Video not found")) from None
    if proj.get("type") == "graph":
        raise HTTPException(400, i18n.L("Это холст, а не раскадровка", "This is a canvas, not a storyboard"))
    return proj


def _scenes(proj: dict) -> list[dict]:
    return (proj.get("plan") or {}).get("scenes") or []


def _scene(proj: dict, sid: str) -> dict:
    s = next((x for x in _scenes(proj) if render.sid(x) == sid), None)
    if not s:
        raise HTTPException(404, i18n.L("Нет такой сцены", "No such scene"))
    return s


# ---------- the marks ----------

def _empty() -> dict:
    return {"version": 1, "scenes": {}, "offers": {}}


def load(pid: str) -> dict:
    """The marks as saved; no file (or one that can't be read) - none, and nothing is written by reading."""
    try:
        d = json.loads(fsio.read_text(projects.folder(pid) / FILE))
        return {"version": 1, "scenes": dict(d.get("scenes") or {}), "offers": dict(d.get("offers") or {})}
    except (OSError, ValueError, TypeError, AttributeError):
        return _empty()


def _change(pid: str, fn) -> dict:
    with _lock(pid):
        f = projects.folder(pid) / FILE
        d = load(pid)
        if f.exists() and d == _empty():
            try:   # unreadable: kept aside instead of writing empty marks over the user's
                json.loads(fsio.read_text(f))
            except (OSError, ValueError):
                fsio.replace(f, f.with_suffix(".json.bad"))
        fn(d)
        fsio.write_json(f, d)
        return d


def marks(proj: dict, d: dict) -> dict[str, dict]:
    """The marks that still hold: of scenes that are there, keep / redraw only of the frame they were put on."""
    out = {}
    for s in _scenes(proj):
        m = d["scenes"].get(render.sid(s))
        if m and (m["mark"] in ("words", "drop") or m.get("frame") == s.get("start_photo")):
            out[render.sid(s)] = m
    return out


def kept(proj: dict) -> set[str]:
    """The scenes whose frame as it is now the user marked «Оставить»: it is not old, whatever changed since (flow.py)."""
    if not proj.get("id") or not any(s.get("start_photo") for s in _scenes(proj)):
        return set()
    return {k for k, m in marks(proj, load(proj["id"])).items() if m["mark"] == "keep"}


def offers(proj: dict, d: dict) -> dict[str, dict]:
    """The other pictures offered for a scene that are still on disk and are not its frame now."""
    base, out = projects.folder(proj["id"]), {}
    for s in _scenes(proj):
        o = d["offers"].get(render.sid(s)) or {}
        items = [x for x in o.get("items") or [] if x.get("file") != s.get("start_photo") and fsio.ready(base / Path(str(x.get("file"))).name)]
        if items:
            out[render.sid(s)] = {"done": bool(o.get("done")), "items": [{k: x.get(k) for k in ("file", "face", "ok")} for x in items]}
    return out


class Mark(BaseModel):
    scene: str = Field(max_length=40)
    mark: Optional[Literal["keep", "redraw", "words", "drop"]] = None   # None - the mark is taken off
    note: str = Field("", max_length=NOTE_LEN)


@router.put("/api/projects/{pid}/storyboard/mark")
def put_mark(pid: str, body: Mark):
    proj = _project(pid)
    s = _scene(proj, body.scene)
    note = " ".join(body.note.split())
    can = _can(proj["plan"], s)
    if body.mark == "redraw" and not can["redraw"]:
        raise HTTPException(400, i18n.L("У этой сцены нет своего кадра", "This scene has no frame of its own"))
    if body.mark == "words":
        if not can["words"]:
            raise HTTPException(400, i18n.L("Эту сцену пишете вы сами: сценарист её не меняет", "You write this scene yourself: the writer does not change it"))
        if not note:
            raise HTTPException(400, i18n.L("Напишите, что изменить", "Say what to change"))

    def put(d: dict) -> None:
        if body.mark == "drop":
            held = marks(proj, d)
            if all(render.sid(x) == body.scene or (held.get(render.sid(x)) or {}).get("mark") == "drop" for x in _scenes(proj)):
                raise HTTPException(409, i18n.L("Это последняя сцена ролика: хотя бы одна должна остаться",
                                                "This is the video's last scene: at least one has to stay"))
        if body.mark:
            d["scenes"][body.scene] = {"mark": body.mark, "frame": s.get("start_photo"), **({"note": note} if body.mark == "words" else {})}
        else:
            d["scenes"].pop(body.scene, None)
        if body.mark == "keep" and body.scene in d["offers"]:   # the frame it has is the choice
            d["offers"][body.scene]["done"] = True
    return _saved(proj, _change(pid, put))


def _saved(proj: dict, d: dict) -> dict:
    return {"marks": marks(proj, d), "offers": offers(proj, d)}


# ---------- the scenes as the page shows them ----------

def _can(plan: dict, s: dict) -> dict:
    return {"redraw": frames.can_draw(plan, s), "words": not prompts.is_raw(s) and not plan.get("manual") and prompts.is_written(s)}


def spans(proj: dict) -> list[tuple[int, int]]:
    """[(first frame, frames)] of each scene in the video, 24 a second: a clip's on its bars, a story's by the shots'
    own lengths (a continuation's first frame is cut, as render.track_starts counts it)."""
    plan, st, fps = proj.get("plan") or {}, proj.get("settings") or {}, graphs.FPS
    out, at = [], 0
    for k, s in enumerate(_scenes(proj)):
        if plan.get("clip"):
            a = round(float(s.get("start") or 0) * fps)
            b = round(float(s.get("end") or 0) * fps) if s.get("end") else a + round(render.scene_seconds(s) * fps)
            out.append((max(at, a), max(1, b - max(at, a))))
        else:
            out.append((at, max(1, render.scene_spec(plan, st, s)[3] - (1 if k and s.get("kind") == "continue" else 0))))
        at = sum(out[-1])
    return out


def _state(proj: dict, s: dict) -> str:
    """What the scene starts from: drawn | own (the user's picture) | portrait (the hero's, no frame drawn yet) | none (a frame
    can be drawn) | text (nothing to draw it from: shot from the words) | cont (the last frame of the scene before)."""
    plan, name = proj["plan"], s.get("start_photo") or ""
    if s.get("kind") != "new":
        return "cont"
    if name and not (projects.folder(proj["id"]) / name).is_file():
        name = ""
    if not name:
        return "none" if frames.can_draw(plan, s) else "text"
    return "drawn" if name.startswith(frames.PREFIX) else "own" if frames.users_start(plan, s) or not frames.can_draw(plan, s) else "portrait"


def view(proj: dict) -> list[dict]:
    plan, out = proj.get("plan") or {}, []
    at = spans(proj)
    for k, s in enumerate(_scenes(proj)):
        head, st = prompts.opener_of(plan, s) or s, _state(proj, s)
        f = s.get("frame") or {}
        out.append({"id": render.sid(s), "at": round(at[k][0] / graphs.FPS, 3), "seconds": round(at[k][1] / graphs.FPS, 3), "state": st,
                    # a continuation is shown on the frame its chain starts from
                    "from": head["index"] if st == "cont" else None,
                    "file": head.get("start_photo") if _state(proj, head) in ("drawn", "own", "portrait") else None,
                    "stale": st == "drawn" and flow.frame_stale(plan, s),
                    "unlike": st == "drawn" and f.get("ok") is False, "face": f.get("face") if st == "drawn" else None, **_can(plan, s)})
    return out


def missing(rows: list[dict]) -> list[int]:
    return [k for k, x in enumerate(rows) if x["state"] in ("none", "portrait")]


# ---------- the studio's remarks ----------
# Advice counted over the plan. Below these lengths a repeat is no fault, and a video all in one place is meant so.
SHORT_CUTS, SHORT_SECONDS = 8, 30
PLACE_RUN, PLACE_RUN_SECONDS = 6, 20    # cuts in a row in one place
PLACE_SHARE, PLACE_ALL = 0.35, 0.8      # one place's share of a longer video: from here it is much, from there it is the idea
FRAMING_RUN = 5
OUTFIT_SECONDS, OUTFIT_PLACES = 90, 5   # a minute in one outfit is usual
ALIKE = 0.7                             # the shared words of two neighbouring actions
_STOP = set("a an the and or of to in on at by for from with into onto over under as is are was be been it its this that he she they him her his "
            "their them then while slowly gently softly quietly still one two camera scene toward towards up down out off".split())


def _place(plan: dict, s: dict) -> tuple[str, str]:
    """(what tells the scene's place from another, its name)"""
    head = prompts.opener_of(plan, s) or s
    x = next((p for p in plan.get("places") or [] if p.get("id") == head.get("place")), None) if head.get("place") else None
    if x:
        return x["id"], x.get("name_ru") or x.get("en") or ""
    first = re.split(r"[,.;]", str(head.get("place_en") or ""))[0]
    return " ".join(re.findall(r"\w+", first.lower())), ""


def _words(plan: dict, s: dict) -> set[str]:
    names = {w for c in plan.get("cast") or [] for w in re.findall(r"\w+", str(c.get("name") or "").lower())}
    text = " ".join(str(b) for b in s.get("beats_en") or [] if b).lower()
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z']+", text)} - _STOP - names


def _runs(keys: list) -> list[tuple[int, int]]:
    """[(first, after the last)] of equal neighbours; an empty key joins nothing."""
    out, a = [], 0
    for k in range(1, len(keys) + 1):
        if k == len(keys) or not keys[k] or keys[k] != keys[a]:
            out.append((a, k))
            a = k
    return out


def remarks(proj: dict) -> list[dict]:
    """[{kind, scenes: [places in the storyboard], …}], the frames' own first. The words are the page's."""
    plan, scenes, rows = proj.get("plan") or {}, _scenes(proj), view(proj)
    out = []
    for kind in ("unlike", "stale"):
        if at := [k for k, x in enumerate(rows) if x[kind]]:
            out.append({"kind": kind, "scenes": at})
    cuts = [s for s in scenes if s.get("kind") == "new" and not prompts.is_raw(s) and prompts.is_written(s)]
    seconds = sum(x["seconds"] for x in rows)
    if len(cuts) < SHORT_CUTS or seconds < SHORT_SECONDS:
        return out
    ix = [s["index"] for s in cuts]

    keys = [_place(plan, s) for s in cuts]
    count: dict[str, list[int]] = {}
    for i, (k, _) in zip(ix, keys):
        if k:
            count.setdefault(k, []).append(i)
    top = max(count.values(), key=len, default=[])
    if len(count) > 1 and len(top) < PLACE_ALL * len(cuts):
        said = set()
        for key, at in count.items():
            name = next(n for k, n in keys if k == key)
            if len(count) > 2 and len(at) >= 10 and len(at) >= PLACE_SHARE * len(cuts):
                out.append({"kind": "place_share", "scenes": at, "all": len(cuts), "place": name})
                said.add(key)
        for a, b in _runs([k for k, _ in keys]):
            long = sum(rows[i]["seconds"] for i in range(ix[a], ix[b - 1] + 1))
            if b - a >= PLACE_RUN and long >= PLACE_RUN_SECONDS and keys[a][0] and keys[a][0] not in said:
                out.append({"kind": "place_run", "scenes": ix[a:b], "place": keys[a][1]})

    # clothes belong to the hero, not to a scene: only a long clip over many places reads as «never changed», and not
    # when the idea itself names the clothes
    cast = plan.get("cast") or []
    if plan.get("clip") and plan.get("mode") == "one" and cast and prompts.kind_of(cast[0]) == "person" and not cast[0].get("outfit_idea") \
            and not any(x.get("group") == "clothes" for x in plan.get("items") or []) \
            and seconds >= OUTFIT_SECONDS and len(cuts) >= 12 and len(count) >= OUTFIT_PLACES:
        worn = [s["index"] for s in cuts if not prompts.no_cast(plan, s) and prompts.has_people(s, plan)]
        if len(worn) >= 10:
            out.append({"kind": "outfit", "scenes": worn, "name": cast[0].get("name") or ""})

    for a, b in _runs([s.get("framing") for s in cuts]):
        if b - a >= FRAMING_RUN and cuts[a].get("framing"):
            out.append({"kind": "framing", "scenes": ix[a:b], "framing": cuts[a]["framing"]})

    # singing to the camera is the same action by design
    alike, ws = [], [set() if s.get("shot") == "sing" else _words(plan, s) for s in cuts]
    for a, b in zip(range(len(cuts) - 1), range(1, len(cuts))):
        both = ws[a] | ws[b]
        if min(len(ws[a]), len(ws[b])) >= 4 and len(ws[a] & ws[b]) / len(both) >= ALIKE:
            if alike and alike[-1][-1] == ix[a]:
                alike[-1].append(ix[b])
            else:
                alike.append([ix[a], ix[b]])
    out += [{"kind": "action", "scenes": x} for x in alike]
    return out


# ---------- the page ----------

def budget(proj: dict) -> int:
    return shotcheck.retake_budget(proj.get("settings") or {})


def waits(proj: dict) -> bool:
    """The autopilot is paused right before the shooting: «Снимать» is its «Продолжить»."""
    ap = autopilot.standing(proj.get("autopilot"))   # an older project's stop of the trial scene is this one
    return bool(ap.get("paused") and not ap.get("finished") and not ap.get("error") and ap.get("stage") in ("storyboard", "trial", "render"))


@router.get("/api/projects/{pid}/storyboard")
def get_storyboard(pid: str):
    """The scenes with their frames, the marks, the offers, the remarks, the animatic - reading writes nothing. A video without
    scenes yet answers too (the page says what to do first)."""
    proj = _project(pid)
    if not _scenes(proj):
        return {"scenes": [], "marks": {}, "offers": {}, "remarks": [], "missing": [], "missing_seconds": 0, "stale_seconds": 0, "budget": budget(proj),
                "waits": False, "draw_problem": None, "animatic": {"state": "none"}}
    rows = view(proj)
    left, old = missing(rows), [k for k, x in enumerate(rows) if x["stale"]]
    return {"scenes": rows, **_saved(proj, load(pid)), "remarks": remarks(proj), "missing": left,
            "missing_seconds": round(frames.estimate(len(left))) if left else 0, "stale_seconds": round(frames.estimate(len(old))) if old else 0,
            "budget": budget(proj), "waits": waits(proj), "draw_problem": picture.edit_problem(), "animatic": animatic(proj)}


# ---------- what it takes ----------

class Cost(BaseModel):
    count: int = Field(MAX_OFFER, ge=1, le=MAX_OFFER)
    options: bool = False   # the other quality's and models' times too: a preview of each, seconds for a long video


@router.post("/api/projects/{pid}/storyboard/cost")
def storyboard_cost(pid: str, body: Cost = Cost()):
    proj = _project(pid)
    if not _scenes(proj):
        raise HTTPException(400, i18n.L("Раскадровка ещё не написана", "The storyboard is not written yet"))
    return cost(proj, load(pid), body.count, body.options)


def cost(proj: dict, d: dict, count: int = MAX_OFFER, options: bool = True) -> dict:
    """What «Применить» and «Снимать» take: the pictures to draw and the scenes to rewrite, the shooting without the dropped
    scenes at the project's settings; with `options` - in the other quality and by the other models that are here too (else None)."""
    plan, held = proj["plan"], marks(proj, d)
    by = {k: [s for s in _scenes(proj) if (held.get(render.sid(s)) or {}).get("mark") == k] for k in ("keep", "redraw", "words", "drop")}
    draw = [s for s in by["redraw"] + by["words"] if frames.can_draw(plan, s)]
    pictures = sum(count if _state(proj, s) in ("drawn", "own") else 1 for s in draw)
    words = len(by["words"]) + sum(1 for s in _scenes(proj) if s.get("ru_dirty") and not prompts.is_raw(s) and s not in by["words"] and s not in by["drop"])
    after = copy.deepcopy(proj)
    if by["drop"]:
        gone = {render.sid(s) for s in by["drop"]}
        after["plan"]["scenes"] = [s for s in after["plan"]["scenes"] if render.sid(s) not in gone]
        after["plan"] = check.plan(after["plan"])
    now, q = render.preview(after), after["settings"].get("quality") or "draft"
    qualities = {x: now["seconds"] if x == q else render.preview(after, x)["seconds"] if options else None for x in graphs.QUALITY_MP}
    mine = videomodels.of(proj["settings"])
    models = []
    for c in videomodels.CARDS.values():
        if c.id == mine.id:
            models.append({"id": c.id, "name": c.name, "seconds": now["seconds"]})
        elif videomodels.offered(c.id) and not videomodels.weights_missing(c):
            other = {**after, "settings": {**after["settings"], "video_model": c.id, **({} if c.track else {"track_sync": False})}}
            models.append({"id": c.id, "name": c.name, "seconds": render.preview(other)["seconds"] if options else None})
    return {"redraw": len(draw), "pictures": pictures, "draw_seconds": round(frames.estimate(pictures)) if pictures else 0,
            "words": words, "words_seconds": round(timings.writer_seconds(plan.get("model") or "", words, 8 + 3 * words)) if words else 0,
            "drop": len(by["drop"]), "scenes": len(after["plan"]["scenes"]), "to_shoot": now["to_shoot"], "cached": now["cached"],
            "seconds": now["seconds"], "spare": now.get("spare") or 0, "rough": bool(now.get("rough")), "per_scene": now["per_scene"], "quality": q, "qualities": qualities, "model": mine.id, "models": models}


class Shooting(BaseModel):
    quality: Optional[str] = Field(None, max_length=10)
    video_model: Optional[str] = Field(None, max_length=20)
    budget: Optional[int] = Field(None, ge=0, le=2)


@router.put("/api/projects/{pid}/storyboard/shooting")
def put_shooting(pid: str, body: Shooting):
    """The quality, the model and the retake budget the shooting goes with. A video of «Сделать ролик» keeps them in its request
    too: its «Продолжить» shoots by that one."""
    if body.quality is not None and body.quality not in graphs.QUALITY_MP:
        raise HTTPException(400, i18n.L("Неизвестное качество", "Unknown quality"))
    card = None
    if body.video_model is not None:
        if not videomodels.offered(body.video_model):
            raise HTTPException(400, i18n.L("Неизвестная модель", "Unknown model"))
        card = videomodels.card(body.video_model)
        if lack := videomodels.weights_missing(card):
            raise HTTPException(400, i18n.L(f"{card.name}: нет файлов ", f"{card.name}: missing files ") + ", ".join(lack))
    _project(pid)

    def put(proj: dict) -> None:
        st, req = proj["settings"], (proj.get("autopilot") or {}).get("req")
        for k, v in (("quality", body.quality), ("video_model", body.video_model)):
            if v is not None:
                st[k] = v
                if isinstance(req, dict):
                    req[k] = v
        if card and not card.track:
            st["track_sync"] = False
        if body.budget is not None:
            st["retake_budget"] = body.budget
    projects.update(pid, put)
    return {"ok": True}


# ---------- «Применить»: the pictures ----------

class Apply(BaseModel):
    count: int = Field(MAX_OFFER, ge=1, le=MAX_OFFER)
    # the writer's jobs just started for the scenes marked «словами»: {scene id: job id}; such a scene is drawn after its job
    words: dict[str, str] = Field(default_factory=dict, max_length=500)


def _busy(pid: str) -> bool:
    return any(j.status in ("queued", "running") and j.kind in ("render", "take", "autopilot", "write", "frame") and j.params.get("project") == pid
               for j in jobs.JOBS.values())


@router.post("/api/projects/{pid}/storyboard/apply")
def apply(pid: str, body: Apply = Apply()):
    """The marked frames drawn. The marks of what is started are taken off; a scene marked «словами» whose rewriting did not start
    keeps its mark. -> {jobs, marks, offers}"""
    with jobs.submitting(pid):
        proj = _project(pid)
        if not _scenes(proj):
            raise HTTPException(400, i18n.L("Раскадровка ещё не написана", "The storyboard is not written yet"))
        if _busy(pid):
            raise HTTPException(409, i18n.L("Над этим роликом уже идёт работа: кадры можно перерисовать после неё",
                                            "This video is already being worked on: the frames can be redrawn after that"))
        held = marks(proj, load(pid))
        go = [s for s in _scenes(proj) if (m := (held.get(render.sid(s)) or {}).get("mark")) == "redraw" or (m == "words" and render.sid(s) in body.words)]
        draw = [s for s in go if frames.can_draw(proj["plan"], s)]
        if draw and (why := picture.edit_problem()):
            raise HTTPException(400, why)
        first = [s["index"] for s in draw if _state(proj, s) not in ("drawn", "own")]
        more = [render.sid(s) for s in draw if s["index"] not in first]
        out = []
        if first:
            from . import main
            out.append(main.project_frames(pid, main.FrameReq(scenes=first)))
        if more:
            out.append(jobs.submit_task("frame", {"project": pid, "scenes": len(more) * body.count, "offer": body.count},
                                        lambda job: draw_offers(job, pid, more, body.count, dict(body.words)),
                                        estimate=frames.estimate(len(more) * body.count)).public())

        def clear(d: dict) -> None:
            for s in go:
                d["scenes"].pop(render.sid(s), None)
        return {"jobs": out, **_saved(proj, _change(pid, clear) if go else load(pid))}


def _shut(proj: dict, o: Optional[dict]) -> None:
    """An offer's pictures off the disk: only the ones drawn here that nothing uses - the user's own picture stays."""
    used = projects.used_files(proj)
    for x in (o or {}).get("items") or []:
        name = Path(str(x.get("file"))).name
        if name.startswith(frames.PREFIX) and name not in used:
            proc.unlink(projects.folder(proj["id"]) / name)


async def draw_offers(job: jobs.Job, pid: str, sids: list[str], count: int, words: dict[str, str]) -> dict:
    """`count` pictures of other seeds for each scene, beside its frame: one try each (the choice is the owner's), kept as they come,
    so a stop loses nothing."""
    total = len(sids) * count
    job.progress.update(total=total, done=0, scene=None, frames=[])
    t0, n, drawn = time.time(), 0, 0
    for sid in sids:
        wrote = jobs.JOBS.get(words.get(sid, ""))
        seed = random.randrange(1, 2**31 - 1 - count * frames.SEED_STEP)
        for k in range(count):
            proj = projects.load(pid)
            s = next((x for x in _scenes(proj) if render.sid(x) == sid), None)
            skip = s is None or not frames.can_draw(proj["plan"], s) or (wrote is not None and wrote.status != "done")
            if skip:
                if s is not None and k == 0:
                    job.progress.setdefault("notes", []).append(i18n.L(f"Сцена {s['index'] + 1}: текст не переписан, кадр остался прежним",
                                                                       f"Scene {s['index'] + 1}: not rewritten, its frame stays"))
                n += count - k
                job.progress.update(done=n)
                break
            job.progress.update(scene=s["index"])
            r = await frames.draw_one(job, proj, s["index"], seed + k * frames.SEED_STEP, tries=1)
            upd = r["update"]
            if frames.cam_wanted(proj["plan"], s):
                upd["frame"]["cam"] = frames.cam_sig(proj["plan"], s)
            item = {"file": upd["start_photo"], "face": upd["frame"].get("face"), "ok": bool(r["ok"]), "update": upd}

            def add(d: dict, fresh: bool = k == 0) -> None:
                if fresh:
                    _shut(projects.load(pid), d["offers"].get(sid))
                    d["offers"][sid] = {"items": [], "done": False, "at": time.time()}
                d["offers"].setdefault(sid, {"items": [], "done": False, "at": time.time()})["items"].append(item)
            _change(pid, add)
            n, drawn = n + 1, drawn + 1
            job.progress.update(done=n)
            job.estimate = round(time.time() - (job.started or t0) + (time.time() - t0) / n * (total - n))
    if not drawn:
        raise EngineError(i18n.L("Кадры не нарисованы: сцены не переписаны или убраны", "No frame drawn: the scenes were not rewritten or are gone"))
    return {"done": drawn, "seconds": round(time.time() - t0, 1)}


class Pick(BaseModel):
    scene: str = Field(max_length=40)
    file: str = Field(max_length=200)


@router.post("/api/projects/{pid}/storyboard/pick")
def pick(pid: str, body: Pick):
    """«Взять»: a picture of the offer becomes the scene's frame, the one it had takes its place in the offer - it can be taken back."""
    _project(pid)
    with _lock(pid), projects.lock(pid):
        proj = _project(pid)
        s = _scene(proj, body.scene)
        d = load(pid)
        items = (d["offers"].get(body.scene) or {}).get("items") or []
        x = next((x for x in items if x.get("file") == body.file), None)
        if x is None or not fsio.ready(projects.folder(pid) / Path(body.file).name):
            raise HTTPException(404, i18n.L("Такого кадра нет", "No such frame"))
        old = {k: copy.deepcopy(s.get(k)) for k in FRAME_KEYS}
        f = old["frame"] or {}
        for k in FRAME_KEYS:
            v = x["update"].get(k, old["framing"] if k == "framing" else None)
            if v is None:
                s.pop(k, None)
            else:
                s[k] = copy.deepcopy(v)
        s["kind"] = "new"
        if s.get("framing") != old["framing"] and prompts.formula(proj["plan"]) >= 2:
            frames.hold_chain(proj["plan"], s, old["framing"])
        proj["plan"] = check.plan(proj["plan"])
        projects.save(proj)

        def swap(d: dict) -> None:
            o = d["offers"][body.scene]
            o["items"] = [y for y in o["items"] if y.get("file") != body.file]
            if old["start_photo"]:
                o["items"].insert(0, {"file": old["start_photo"], "face": f.get("face"), "ok": f.get("ok") is not False, "update": old})
            o["done"] = True
            d["scenes"][body.scene] = {"mark": "keep", "frame": body.file}
        return _saved(proj, _change(pid, swap))


@router.delete("/api/projects/{pid}/storyboard/offers/{sid}")
def close_offer(pid: str, sid: str):
    """«Убрать варианты»: the pictures not taken leave the disk."""
    proj = _project(pid)
    _scene(proj, sid)

    def shut(d: dict) -> None:
        _shut(proj, d["offers"].pop(sid, None))
    return _saved(proj, _change(pid, shut))


# ---------- the animatic ----------
# The frames one after another at the scenes' real times over the song: the order and the rhythm, seen in seconds. ffmpeg on
# the processor; one small file, made again only when what it shows has changed.
ANIMATIC_DIR = "storyboard"
ANIMATIC_V = 1
ANIMATIC_SIDE = 640
ANIMATIC_SECONDS = 600
ANIMATIC_SCENES = 300
ANIMATIC_TIMEOUT = 150


def _track(proj: dict) -> Optional[tuple[Path, float, float]]:
    """(file, where the video's start is in it, its volume); None - a silent animatic."""
    tr = (proj.get("settings") or {}).get("track") or {}
    f = projects.node_file(projects.folder(proj["id"]), tr.get("file"))
    if not f or not f.is_file():
        return None
    from . import music
    m = music.settings(tr)
    return f, m["offset"], m["volume"]


def _small(proj: dict) -> tuple[int, int]:
    w, h = render.size(proj["settings"])
    k = ANIMATIC_SIDE / max(w, h)
    return max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)


def _sig(proj: dict, rows: list[dict], at: list[tuple[int, int]]) -> str:
    base, tr = projects.folder(proj["id"]), _track(proj)
    seen = [[a, n, render.file_sha(base / x["file"]) if x["file"] else "", "" if x["state"] in ("drawn", "own", "portrait") else x["state"] + _says(s)]
            for (a, n), x, s in zip(at, rows, _scenes(proj))]
    return hashlib.sha1(json.dumps([ANIMATIC_V, _small(proj), seen, [render.file_sha(tr[0]), tr[1], tr[2]] if tr else None],
                                   ensure_ascii=False).encode()).hexdigest()[:16]


def _files(pid: str) -> list[Path]:
    return sorted((projects.folder(pid) / ANIMATIC_DIR).glob("animatic_*.mp4"))


def animatic(proj: dict) -> dict:
    rows, at = view(proj), spans(proj)
    want = f"animatic_{_sig(proj, rows, at)}.mp4"
    have = [f.name for f in _files(proj["id"]) if fsio.ready(f) and ".part-" not in f.name]
    seconds = round(sum(at[-1]) / graphs.FPS, 2) if at else 0
    return {"state": "ready" if want in have else "stale" if have else "none", "file": f"{ANIMATIC_DIR}/{want}" if want in have else None,
            "seconds": seconds, "sound": _track(proj) is not None, "too_long": seconds > ANIMATIC_SECONDS or len(at) > ANIMATIC_SCENES}


def _says(s: dict) -> str:
    return " ".join(" ".join(str(b).split()) for b in s.get("beats_ru") or [s.get("ru") or ""] if b)[:300]


def _still(proj: dict, k: int, x: dict, s: dict, size: tuple[int, int]) -> Image.Image:
    """A scene's picture in the animatic: its frame with its number; a continuation - the frame it goes on from, dimmed, with its
    words; a scene without a frame - its words."""
    w, h = size
    im = sheet._open(projects.folder(proj["id"]) / x["file"]) if x["file"] else None
    out = ImageOps.fit(im, size, Image.LANCZOS) if im else Image.new("RGB", size, (28, 28, 28))
    text = "" if x["state"] in ("drawn", "own", "portrait") else _says(s)
    if x["state"] == "cont" and im:
        out = Image.blend(out, Image.new("RGB", size, (0, 0, 0)), 0.45)
    d = ImageDraw.Draw(out)
    small = sheet.font(max(13, round(min(w, h) / 20)))
    line = round(small.size * 1.3)
    if text:
        lines = sheet.wrap(text, small, w - 32, 4)
        y = h - 14 - line * len(lines)
        d.rectangle((0, y - 8, w, h), fill=(0, 0, 0))
        for t in lines:
            d.text((16, y), t, font=small, fill=(255, 255, 255))
            y += line
    d.rectangle((8, 8, 20 + d.textlength(str(k + 1), font=small), 12 + line), fill=(0, 0, 0))
    d.text((14, 9), str(k + 1), font=small, fill=(255, 255, 255))
    return out


@router.post("/api/projects/{pid}/storyboard/animatic")
def make_animatic(pid: str):
    """«Посмотреть с музыкой»: the animatic made (or taken as it is, when nothing changed). Not a job: the video card's queue may be
    hours long, and this takes seconds of the processor."""
    proj = _project(pid)
    if not _scenes(proj):
        raise HTTPException(400, i18n.L("Раскадровка ещё не написана", "The storyboard is not written yet"))
    lock = fsio.lock("animatic:" + pid)
    if not lock.acquire(timeout=0.1):
        raise HTTPException(409, i18n.L("Предпросмотр уже собирается", "The preview is already being made"))
    try:
        now = animatic(proj)
        if now["state"] == "ready":
            return now
        if now["too_long"]:
            raise HTTPException(400, i18n.L(f"Предпросмотр собирается до {ANIMATIC_SECONDS // 60} минут и {ANIMATIC_SCENES} сцен",
                                            f"The preview takes up to {ANIMATIC_SECONDS // 60} minutes and {ANIMATIC_SCENES} scenes"))
        rows, at = view(proj), spans(proj)
        dest = projects.folder(pid) / ANIMATIC_DIR / f"animatic_{_sig(proj, rows, at)}.mp4"
        dest.parent.mkdir(exist_ok=True)
        try:
            _build(proj, rows, at, dest)
        except (proc.subprocess.SubprocessError, OSError) as e:
            raise HTTPException(500, i18n.L("Предпросмотр не собрался: ", "The preview was not made: ") + str(e)[-300:]) from e
        for f in _files(pid):
            if f != dest:
                proc.unlink(f)
        return animatic(proj)
    finally:
        lock.release()


def _build(proj: dict, rows: list[dict], at: list[tuple[int, int]], dest: Path) -> None:
    fps, size, tr = graphs.FPS, _small(proj), _track(proj)
    total = sum(at[-1]) / fps
    with tempfile.TemporaryDirectory(prefix="rv_animatic_") as tmp:
        lines = ["ffconcat version 1.0"]
        for k, (x, s) in enumerate(zip(rows, _scenes(proj))):
            _still(proj, k, x, s, size).save(Path(tmp) / f"{k:04d}.png", compress_level=1)
            until = at[k + 1][0] if k + 1 < len(at) else sum(at[k])   # a gap between two scenes holds the picture before it
            lines += [f"file {k:04d}.png", f"duration {(until - (at[k][0] if k else 0)) / fps:.6f}"]
        lines.append(f"file {len(rows) - 1:04d}.png")
        (Path(tmp) / "list.txt").write_text("\n".join(lines), encoding="utf-8")
        sound = ["-ss", f"{tr[1]:.4f}", "-i", str(tr[0])] if tr else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        fade = max(0.0, total - 0.6)
        with fsio.output(dest) as part:
            # -r on the picture's side only: the cuts fall on the 24 fps grid the shots are cut on
            r = proc.run([config.FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(Path(tmp) / "list.txt"), *sound,
                          "-map", "0:v:0", "-map", "1:a:0", "-vf", f"fps={fps}:round=near,format=yuv420p",
                          "-af", f"volume={tr[2] if tr else 1:.3f},apad,afade=t=out:st={fade:.3f}:d=0.6", "-t", f"{total:.4f}",
                          "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-g", str(fps), "-threads", "4", "-c:a", "aac", "-b:a", "128k",
                          "-movflags", "+faststart", str(part)], capture_output=True, text=True, timeout=ANIMATIC_TIMEOUT)
            if r.returncode:
                raise OSError((r.stderr or "").strip()[-300:] or "ffmpeg")
