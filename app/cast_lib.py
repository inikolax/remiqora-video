"""A project's heroes and the actor library (the creation flow's stage 3, «Состав»): one
hero editor for every kind of hero, with three ways between the project and the Library:

  «Заменить актёра» / «+ Герой»  - hero i becomes a COPY of a library actor (actors.cast_member: the words, the
                                   pictures copied into the project, the actor's stamp at the copy `actor_v`);
  «Обновить из Библиотеки»       - the copy made again from the actor as they are now, when their stamp differs (the
                                   project never follows the Library by itself - by design: a copy, never a
                                   live link); the hero's voice sample stays;
  «В Библиотеку»                 - the hero saved as a new actor in one click, and the hero linked to it (`actor`,
                                   `actor_v`) so that «Обновить» works from then on.

A hero changed through the Library is an edit like any other: the first frames drawn with the hero before are marked
old (flow.mark_frames) and the shots follow by their keys (the pictures' bytes, the words in the prompt), so the
ribbon says «устарело»; the page asks what it costs first (POST /flow/cost with `actor` / `refresh`). A library actor's
face holds on H3 by itself (ref_photo + ref_all, as a story with actors has it).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import actors, i18n, jobs, projects
from .planner import check

router = APIRouter()

MAX_HEROES = actors.MAX_CAST


def base_of(proj: dict, aid: str) -> Optional[Path]:
    """The library an actor of this project lives in: the project's series' own when it is there, else the shared one."""
    return actors.library_for(proj, aid)


def newer(proj: dict) -> list[int]:
    """The heroes whose library actor changed since the project copied them (their stamp differs from `actor_v`)."""
    out = []
    for i, c in enumerate((proj.get("plan") or {}).get("cast") or []):
        aid = c.get("actor")
        if isinstance(aid, str) and aid and c.get("actor_v"):
            now = actors.stamp(aid, base_of(proj, aid))
            if now and now != c["actor_v"]:
                out.append(i)
    return out


def linked(proj: dict) -> list[int]:
    """The heroes linked to an actor that is in the Library now (a deleted actor leaves a plain hero)."""
    return [i for i, c in enumerate((proj.get("plan") or {}).get("cast") or [])
            if isinstance(c.get("actor"), str) and c["actor"] and actors.exists(c["actor"], base_of(proj, c["actor"]))]


def put_member(plan: dict, i: int, new: dict, keep_voice: bool = False) -> None:
    """Hero i becomes `new` (i == len(cast): a hero added). The frames drawn with the hero before are marked old when the
    hero's pictures or words changed; the hero's scenes (`who`) stay theirs; in a clip, character 1's picture is the
    singer's too (as hero._set_photo has it). The face holds by itself when the new hero has a picture."""
    from .flow import mark_frames
    cast = plan.setdefault("cast", [])
    old = cast[i] if i < len(cast) else None
    if old is not None:
        if keep_voice and old.get("voice"):
            new["voice"] = old["voice"]
        if any(old.get(k) != new.get(k) for k in ("photo", "face", "actor", "actor_v", "en", "outfit_en")):
            mark_frames(plan, i)   # before the swap: the frames that had the hero before
        cast[i] = new
    else:
        cast.append(new)
    was, now = (old or {}).get("photo"), new.get("photo")
    clip = plan.get("clip")
    if clip and i == 0 and now and was != now and (not clip.get("photo") or clip.get("photo") == was):
        from .llm import writer
        clip["photo"] = now
        for s in plan.get("scenes") or []:
            if was and s.get("start_photo") == was:
                s.pop("start_photo")
            writer.clip_shot(plan, s, s.get("shot"))
    if now and plan.get("mode") != "none":
        plan["ref_photo"] = plan["ref_all"] = True


def _busy(pid: str) -> bool:
    """A job of this project reads the heroes' pictures now: a shot, a frame, the autopilot, a portrait being drawn."""
    return any(j.status in ("queued", "running") and j.params.get("project") == pid
               and j.kind in ("render", "take", "frame", "autopilot", "cast_tries", "draw", "describe")
               for j in jobs.JOBS.values())


def _load(pid: str) -> dict:
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    if not (proj.get("plan") or {}).get("scenes"):
        raise HTTPException(400, i18n.L("У ролика ещё нет сценария", "The video has no script yet"))
    return proj


def _refuse_busy(pid: str) -> None:
    if _busy(pid):
        raise HTTPException(409, i18n.L("Сейчас идёт работа с героями этого ролика — подождите, пока она закончится",
                                        "Something is working with this video's heroes now: wait until it is done"))


def check_actor(proj: dict, i: int, aid: str) -> Optional[Path]:
    """Whether hero i may become actor `aid`: a video with people, a hero that is there or the next one (up to three
    heroes in a several-people video, the first in an empty cast), the actor known, with a picture, not another hero
    already. -> the actor's library; HTTPException with the user's words."""
    plan = proj["plan"]
    cast = plan.get("cast") or []
    if plan.get("mode") == "none":
        raise HTTPException(400, i18n.L("В этом ролике нет людей", "This video has no people"))
    room = MAX_HEROES if plan.get("mode") == "several" else 1
    if not 0 <= i <= len(cast) or (i == len(cast) and len(cast) >= room):
        raise HTTPException(404 if i > len(cast) or i < 0 else 400,
                            i18n.L("Нет такого героя" if i != len(cast) else f"Героев не больше {room}",
                                   "No such hero" if i != len(cast) else f"At most {room} heroes"))
    base = base_of(proj, aid)
    try:
        actors.checked([aid], base=base)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if any(k != i and c.get("actor") == aid for k, c in enumerate(cast)):
        raise HTTPException(400, i18n.L("Этот актёр уже играет другого героя", "This actor already plays another hero"))
    return base


def _tag(folder: Path, aid: str, base: Optional[Path]) -> str:
    """A fresh copy's files: `<aid>.png` the first time, `<aid>_<stamp>.png` beside an older copy (a job may read it)."""
    return "" if not (folder / f"{aid}.png").exists() else "_" + actors.stamp(aid, base)[:6]


class ActorPick(BaseModel):
    actor: str = Field(..., max_length=64)


@router.post("/api/projects/{pid}/cast/{i}/actor")
def cast_actor(pid: str, i: int, body: ActorPick):
    """«Заменить актёра» (i: a hero there) / «+ Герой из Библиотеки» (i: the next one): the hero is a copy of the actor."""
    proj = _load(pid)
    _refuse_busy(pid)
    base = check_actor(proj, i, body.actor)
    folder = projects.folder(pid)
    put_member(proj["plan"], i, actors.cast_member(body.actor, folder, base, _tag(folder, body.actor, base)))
    proj["plan"] = check.plan(proj["plan"])
    return projects.save(proj)


@router.post("/api/projects/{pid}/cast/{i}/refresh")
def cast_refresh(pid: str, i: int):
    """«Обновить из Библиотеки»: the hero copied again from their actor as the actor is now (the voice sample stays)."""
    proj = _load(pid)
    _refuse_busy(pid)
    cast = proj["plan"].get("cast") or []
    if not 0 <= i < len(cast):
        raise HTTPException(404, i18n.L("Нет такого героя", "No such hero"))
    aid = cast[i].get("actor")
    if not isinstance(aid, str) or not aid or not actors.exists(aid, base_of(proj, aid)):
        raise HTTPException(400, i18n.L("Этого героя нет в Библиотеке", "This hero is not in the Library"))
    base = check_actor(proj, i, aid)
    folder = projects.folder(pid)
    put_member(proj["plan"], i, actors.cast_member(aid, folder, base, _tag(folder, aid, base)), keep_voice=True)
    proj["plan"] = check.plan(proj["plan"])
    return projects.save(proj)


class ToLibrary(BaseModel):
    name: str = Field("", max_length=200)


@router.post("/api/projects/{pid}/cast/{i}/library")
def cast_to_library(pid: str, i: int, body: ToLibrary = ToLibrary()):
    """«В Библиотеку»: the hero becomes a new actor (the look, the outfit, the kind, the picture) and is linked to it.
    A hero already linked to an actor in the Library is refused: that actor is theirs («Обновить из Библиотеки»).
    -> {actor, project}."""
    proj = _load(pid)
    cast = proj["plan"].get("cast") or []
    if not 0 <= i < len(cast):
        raise HTTPException(404, i18n.L("Нет такого героя", "No such hero"))
    c = cast[i]
    if i in linked(proj):
        raise HTTPException(400, i18n.L("Этот герой уже в Библиотеке", "This hero is in the Library already"))
    if not any((c.get(k) or "").strip() for k in ("en", "ru")) and not c.get("photo"):
        raise HTTPException(400, i18n.L("У героя нет ни описания, ни фото", "The hero has neither a look nor a photo"))
    d = dict(c)
    if not d.get("photo") and d.get("from_photo") and proj["settings"].get("photo"):
        d["photo"] = proj["settings"]["photo"]   # the hero described from the project's photo: that photo is theirs
    name = body.name.strip() or (c.get("name") or "").strip() or i18n.L(f"Герой {i + 1}", f"Hero {i + 1}")
    a = actors.from_hero(d, projects.folder(pid), name, None)
    c["actor"], c["actor_v"] = a["id"], actors.stamp(a["id"])
    if not (c.get("name") or "").strip():
        c["name"] = name
    return {"actor": a, "project": projects.save(proj)}
