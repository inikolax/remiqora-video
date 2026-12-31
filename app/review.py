"""«Просмотр» (#/p/<id>/review): the owner goes through every shot scene in one go and marks them.

The marks and the notes at a second live in the project's folder in their own file, review.json - not in project.json,
which a running job writes:
  {"version": 1,
   "scenes": {<scene id>: {"mark": "keep"|"redo", "seed": <take>, "key": <its shot's cache key or null>}},
   "notes": [{"id", "scene": <scene id>, "seed": <take>, "t": seconds into the shot, "text", "at": timestamp}]}
A mark is about one picture: the page shows it only while the scene's chosen take and its shot key are those of the
mark, so a scene shot again (or one whose continuation was) is «not seen» again.

Choosing a take, reshooting and taking a scene out are not done here by new means: the page picks a take as the board
does (PUT /api/projects/{pid}), reshoots by POST …/scenes/{i}/retake + …/render, and «убрать» is the montage's own `off`
list (app/edit.py), so «Монтаж» shows the same and nothing on disk is deleted. This module only answers what a reshoot
of the marked scenes will take, by render.preview of a copy of the project.
"""
from __future__ import annotations

import copy
import json
import time
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import edit, fsio, i18n, projects, render

router = APIRouter()

FILE = "review.json"
NOTE_LEN = 500
NOTES_MAX = 500


def _lock(pid: str):
    return fsio.lock("review:" + pid)


def _project(pid: str) -> dict:
    try:
        proj = projects.load(pid)
    except projects.NotFound:
        raise HTTPException(404, i18n.L("Ролик не найден", "Video not found")) from None
    if not (proj.get("plan") or {}).get("scenes"):
        raise HTTPException(400, i18n.L("Раскадровка ещё не написана", "The storyboard is not written yet"))
    return proj


def _scene(proj: dict, sid: str) -> dict:
    s = next((x for x in proj["plan"]["scenes"] if x.get("id") == sid), None)
    if not s:
        raise HTTPException(404, i18n.L("Нет такой сцены", "No such scene"))
    return s


def _empty() -> dict:
    return {"version": 1, "scenes": {}, "notes": []}


def load(pid: str) -> dict:
    """The review as saved; no file (or one that can't be read) - an empty one, and nothing is written by reading."""
    try:
        d = json.loads(fsio.read_text(projects.folder(pid) / FILE))
        return {"version": 1, "scenes": dict(d.get("scenes") or {}), "notes": list(d.get("notes") or [])}
    except (OSError, ValueError, TypeError, AttributeError):
        return _empty()


def _change(pid: str, fn) -> dict:
    with _lock(pid):
        f = projects.folder(pid) / FILE
        d = load(pid)
        if f.exists() and d == _empty():
            try:   # unreadable: keep it aside instead of writing an empty review over the user's notes
                json.loads(fsio.read_text(f))
            except (OSError, ValueError):
                fsio.replace(f, f.with_suffix(".json.bad"))
        fn(d)
        fsio.write_json(f, d)
        return d


@router.get("/api/projects/{pid}/review")
def get_review(pid: str):
    _project(pid)
    return load(pid)


class Mark(BaseModel):
    scene: str = Field(max_length=40)
    mark: Optional[Literal["keep", "redo"]] = None   # None - the mark is taken off
    seed: int = 0
    key: Optional[str] = Field(None, max_length=64)


@router.put("/api/projects/{pid}/review/mark")
def put_mark(pid: str, body: Mark):
    _scene(_project(pid), body.scene)

    def put(d: dict) -> None:
        if body.mark:
            d["scenes"][body.scene] = {"mark": body.mark, "seed": body.seed, "key": body.key}
        else:
            d["scenes"].pop(body.scene, None)
    return _change(pid, put)


class Note(BaseModel):
    scene: str = Field(max_length=40)
    seed: int = 0
    t: float = Field(0, ge=0, le=36000)
    text: str = Field(min_length=1, max_length=NOTE_LEN)


@router.post("/api/projects/{pid}/review/notes")
def add_note(pid: str, body: Note):
    _scene(_project(pid), body.scene)
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(400, i18n.L("Замечание пустое", "The note is empty"))

    def put(d: dict) -> None:
        if len(d["notes"]) >= NOTES_MAX:
            raise HTTPException(400, i18n.L("Замечаний слишком много: уберите старые", "Too many notes: remove the old ones"))
        d["notes"].append({"id": uuid.uuid4().hex[:8], "scene": body.scene, "seed": body.seed,
                           "t": round(body.t, 2), "text": text, "at": time.time()})
    return _change(pid, put)


@router.delete("/api/projects/{pid}/review/notes/{nid}")
def delete_note(pid: str, nid: str):
    _project(pid)

    def cut(d: dict) -> None:
        d["notes"] = [n for n in d["notes"] if n.get("id") != nid]
    return _change(pid, cut)


class Drop(BaseModel):
    scene: str = Field(max_length=40)
    drop: bool


@router.put("/api/projects/{pid}/review/drop")
def put_drop(pid: str, body: Drop):
    """«Убрать» / «Вернуть»: the scene into or out of the montage's `off` list. Its clips stay in the saved montage, so
    a scene brought back has its trims again; its shots stay on disk. Answers with the montage now saved (None: none)."""
    _scene(_project(pid), body.scene)
    with projects.lock(pid):
        proj = _project(pid)
        edit.ensure_ids(proj["plan"])
        ids = [s["id"] for s in proj["plan"]["scenes"]]
        had = proj.get("edit")
        ed = copy.deepcopy(had) if had else {"version": 2, "clips": [], "off": []}
        off = [x for x in ed.get("off") or [] if x != body.scene]
        if body.drop:
            off.append(body.scene)
            if all(i in off for i in ids):
                raise HTTPException(409, i18n.L("Это последняя сцена ролика: хотя бы одна должна остаться",
                                                "This is the video's last scene: at least one has to stay"))
        ed["off"] = off
        # a montage that says nothing but «no scene is off» is no montage: the video is the storyboard's again
        if not off and not _says_more(ed):
            proj.pop("edit", None)
        elif had or body.drop:
            proj["edit"] = ed
        else:
            return {"edit": None}
        saved = projects.save(proj)
    return {"edit": saved.get("edit")}


def _says_more(ed: dict) -> bool:
    return any(v not in (None, [], {}, 0, False, "") for k, v in ed.items() if k not in ("version", "off", "lut_mix"))


class Cost(BaseModel):
    scenes: list[str] = Field(default_factory=list, max_length=500)


@router.post("/api/projects/{pid}/review/cost")
def review_cost(pid: str, body: Cost):
    return cost(_project(pid), body.scenes)


def cost(proj: dict, marked: list[str]) -> dict:
    """What «Переснять отмеченные» will shoot: each marked scene with a shot gets a take not shot yet on a copy of the
    project (nothing is saved), and render.preview says the rest. `marked` - the marked scenes shot anew; `follow` -
    shot with them because they go on from their last frame; `other` - not shot as the storyboard is now anyway (the
    same «Снять ролик» shoots them). Numbers are the scenes' places in the storyboard."""
    now = render.preview(copy.deepcopy(proj))
    after = copy.deepcopy(proj)
    want = set(marked)
    ids = now["ids"]
    plan = after["plan"]
    for k, s in enumerate(plan["scenes"]):
        if k >= len(ids) or ids[k] not in want:
            continue
        chosen = next((t for t in now["takes"][k] if t["seed"] == render._seed(plan, s)), None)
        if not chosen or not (chosen["cached"] or chosen.get("raw_cached")):
            continue   # nothing shot: it is shot as it is, with no new take
        seeds = render.takes_of(plan, s)
        new = 1
        while new in seeds:
            new += 1
        s["takes"], s["seed"] = [*seeds, new], new
    pre = render.preview(after)
    shoot = [k for k, x in enumerate(pre["scenes"]) if x == "shoot"]
    old = {k for k, x in enumerate(now["scenes"]) if x == "shoot"}
    mine = [k for k in shoot if k < len(ids) and ids[k] in want]
    return {"seconds": pre["seconds"], "shoot": shoot, "marked": mine,
            "follow": [k for k in shoot if k not in old and k not in mine],
            "other": [k for k in shoot if k in old and k not in mine]}
