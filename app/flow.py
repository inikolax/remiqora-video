"""The video's own screen as the six steps (the creation flow's stage 2): Сценарий → Состав
→ Места → Кадры → Съёмка → Монтаж (autopilot.FLOW), each with its state and its facts, and what an edit will cost
before it is made.

A step's state, from the project as it is and render.preview (the cache: what is shot as the storyboard is now):
  done  - its work is there and matches the storyboard;
  todo  - not yet (or not all);
  stale - made, but from something that changed since: a hero's portrait older than their words (cast photo_stale),
          a place's picture older than its words (places stale), a frame drawn in a place's older picture or with a
          hero's older portrait (frame.place / frame.hero_stale), a scene shot before but not as it is now (its shot in
          the last render, its key not in the cache), the assembled video older than its shots, its montage, its music
          or its output;
  wait  - the autopilot waits for the user here: «на каждом шаге» paused before this step, or a stop of «на ключевых»
          (the hero's pick, the storyboard before the shooting);
  off   - the step has nothing to do in this video (nobody in the frame, no places, no frame to draw).
«Running» is the page's: it sees the live jobs (lib/flow.ts).

cost(): the edit applied to a copy of the project (as PUT /api/projects/{pid} or the casting's pick would apply it,
nothing saved), the copy's preview against the project's: the scenes shot now that will be shot again, the frames that
will be old, whether the video is assembled again, and the minutes at this machine's speed.

left(): what «Продолжить» will make again and make new, before it does (autopilot._again goes by the same).
"""
from __future__ import annotations

import copy
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autopilot, i18n, picture, post, projects, render, videomodels
from .engine import graphs
from .planner import check, prompts

router = APIRouter()

STEPS = tuple(step for step, _ in autopilot.FLOW)


def _q(proj: dict) -> str:
    return proj["settings"].get("quality") or "draft"


def _saved_shot_ids(proj: dict, q: str) -> set:
    """The scenes the last render of quality q shot (their shots stay on disk as takes)."""
    r = (proj.get("renders") or {}).get(q) or {}
    return {x.get("id") for x in r.get("shots") or [] if x.get("id")}


def _place_pic(plan: dict, s: dict) -> Optional[str]:
    from . import places
    if plan.get("places_off"):
        return None
    x = places.of_scene(plan, s)
    return (x or {}).get("photo") or None


def frame_stale(plan: dict, s: dict) -> bool:
    """A drawn first frame older than what it was drawn from: the place's picture redrawn since (frame.place, the
    inspector's «кадр старше картинки места»), or a hero's portrait changed since (frame.hero_stale, hero._set_photo)."""
    from . import frames
    if not (s.get("start_photo") or "").startswith(frames.PREFIX):
        return False
    f = s.get("frame") or {}
    if f.get("hero_stale"):
        return True
    pic = _place_pic(plan, s)
    return bool(pic and f.get("place") and f["place"] != pic)


def mark_frames(plan: dict, i: int) -> int:
    """Hero i's portrait changed: the drawn frames they are in were drawn with the portrait before - marked
    (frame.hero_stale) until drawn again (a new frame replaces `frame` whole). -> how many."""
    from . import frames
    n = 0
    for s in plan.get("scenes") or []:
        if (s.get("start_photo") or "").startswith(frames.PREFIX) and isinstance(s.get("frame"), dict) and i in frames.frame_people(plan, s):
            if not s["frame"].get("hero_stale"):
                s["frame"]["hero_stale"] = True
                n += 1
    return n


def _shots(proj: dict, est: dict) -> tuple[set, set]:
    """({ids shot as the storyboard is now}, {ids stale}) at the project's quality: stale - a scene the last render
    shot whose key is not in the cache any more, and a shot scene that starts from a stale frame (it is shot again once
    the frame is drawn again), with the continuations that start from it."""
    from . import storyboard
    plan = proj.get("plan") or {}
    ids, states, takes = est.get("ids") or [], est.get("scenes") or [], est.get("takes") or []
    by_id = {s.get("id"): s for s in plan.get("scenes") or []}
    cached, stale = set(), set()
    saved = _saved_shot_ids(proj, est.get("quality") or _q(proj))
    for k, sid in enumerate(ids):
        s = by_id.get(sid) or {}
        if k < len(states) and states[k] == "cached":
            cached.add(sid)
            continue
        chosen = next((x for x in (takes[k] if k < len(takes) else []) or [] if x.get("seed") == s.get("seed")), {})
        if sid in saved and not chosen.get("raw_cached"):   # «Починить лица»: the shot is there, only its fix is not
            stale.add(sid)
    old_start, keep = set(), storyboard.kept(proj)
    for s in plan.get("scenes") or []:
        src = prompts.from_of(plan, s)
        if (frame_stale(plan, s) and render.sid(s) not in keep) or (src is not None and src.get("id") in old_start):
            old_start.add(s.get("id"))
    stale |= old_start & cached
    return cached - stale, stale


def state(proj: dict, est: Optional[dict] = None) -> dict:
    """Every step's state and facts (the module's doc), the step the autopilot waits at, and the stored level of
    «Останавливаться» for the next «Продолжить». `est`: render.preview at the project's quality, when the caller
    has it."""
    from . import cast_lib, frames, storyboard
    plan = proj.get("plan") or {}
    scenes = plan.get("scenes") or []
    n = len(scenes)
    out: dict[str, dict] = {}

    written = sum(1 for s in scenes if prompts.is_written(s))
    out["script"] = {"state": "done" if n and written == n else "todo", "scenes": n, "written": written,
                     "seconds": plan.get("seconds") or proj["settings"].get("seconds")}

    cast = plan.get("cast") or []
    if not plan or plan.get("mode") == "none":
        cast_st = "off" if plan else "todo"
    elif not cast:
        cast_st = "todo"
    elif any(c.get("photo_stale") and prompts.has_photo(c) for c in cast):
        cast_st = "stale"
    else:
        cast_st = "done" if all(prompts.has_photo(c) or (c.get("en") or "").strip() for c in cast) else "todo"
    out["cast"] = {"state": cast_st, "names": [c.get("name") or "" for c in cast], "n": len(cast),
                   "photos": sum(1 for c in cast if prompts.has_photo(c)),
                   "stale": sum(1 for c in cast if c.get("photo_stale") and prompts.has_photo(c)),
                   # the Library: the heroes linked to an actor there, and those whose actor changed since the copy
                   "linked": cast_lib.linked(proj), "newer": cast_lib.newer(proj)}

    pl = [x for x in plan.get("places") or []] if not plan.get("places_off") else []
    drawn_pl = sum(1 for x in pl if x.get("photo"))
    stale_pl = sum(1 for x in pl if x.get("stale") and x.get("photo"))
    out["places"] = {"state": "off" if plan and not pl else "stale" if stale_pl else "done" if pl and drawn_pl == len(pl) else "todo",
                     "n": len(pl), "drawn": drawn_pl, "stale": stale_pl}

    drawable = [s for s in scenes if frames.auto_draw(plan, s)]   # the user's own first picture is not a frame to draw
    drawn = [s for s in drawable if (s.get("start_photo") or "").startswith(frames.PREFIX)]
    keep = storyboard.kept(proj)   # «Оставить» on the storyboard: the user has seen it and takes it
    old = [s for s in drawn if frame_stale(plan, s) and render.sid(s) not in keep]

    if est is None and scenes:
        est = render.preview(proj)
    est = est or {}
    cached, stale = _shots(proj, est) if scenes else (set(), set())
    shot = len(cached) + len(stale)   # a stale scene is shot, only not as it is now
    fr_st = ("off" if plan and (not drawable or (not drawn and shot)) else "stale" if old
             else "done" if drawable and len(drawn) == len(drawable) else "todo")
    out["frames"] = {"state": fr_st, "n": len(drawable), "drawn": len(drawn), "stale": len(old), "stale_at": [x["index"] for x in old],
                     "secs": round(frames.estimate(len(drawable) - len(drawn) + len(old))) if len(drawable) > len(drawn) or old else 0}

    to_shoot = est.get("to_shoot")
    out["shoot"] = {"state": "stale" if stale else "done" if n and to_shoot == 0 else "todo", "n": n, "shot": len(cached),
                    "stale": len(stale), "stale_at": [x["index"] for x in scenes if x.get("id") in stale], "secs": est.get("seconds") if to_shoot else 0, "spare": est.get("spare") if to_shoot else 0, "rough": bool(est.get("rough")), "quality": est.get("quality") or _q(proj)}

    saved = (proj.get("renders") or {}).get(_q(proj)) or {}
    # a video without the scenes that could not be shot (render.run): which of them are still to be shot, and why
    index = {x.get("id"): x["index"] for x in scenes}
    failed = [{"index": index[x["id"]], "id": x["id"], "why": x.get("why") or ""} for x in saved.get("failed") or []
              if x.get("id") in index and x["id"] not in cached] if not saved.get("complete") else []
    out["shoot"]["failed"] = failed
    built = _built(saved)
    # those scenes alone do not make the video old: it was built without them on purpose
    redo = bool((to_shoot or 0) > len(failed) or stale or est.get("remix") or est.get("reedit") or est.get("refinish"))
    out["edit"] = {"state": "stale" if built and redo else "done" if built else "todo", "built": built,
                   "duration": saved.get("duration") if built else None,
                   "out": (saved.get("out_tag") or (saved.get("up_size") and "1080p") or "") if built else post.tag(post.output_of(proj["settings"])) or "",
                   "remix": bool(est.get("remix")), "reedit": bool(est.get("reedit")), "refinish": bool(est.get("refinish"))}

    ap = autopilot.standing(proj.get("autopilot"))
    wait = None
    if ap.get("paused") and ap.get("stage") and not ap.get("finished") and not ap.get("error"):
        wait = autopilot.FLOW_OF.get(ap["stage"])
    if wait:
        out[wait]["state"] = "wait"
    req = ap.get("req") or {}
    # as «Продолжить» reads it (autopilot.resume): a request saved before `stops` - its `ask`, none - it never stopped
    stops = (req.get("stops") or ("key" if req.get("ask") is True else "never")) if req else None
    return {"steps": [{"id": k, **out[k]} for k in STEPS], "wait": wait, "stops": stops,
            "stage": ap.get("stage") if ap and not ap.get("finished") else None,
            "paused": bool(ap.get("paused")) and not ap.get("error"), "stopped": bool(ap.get("stopped")), "error": ap.get("error") or None,
            "finished": bool(ap.get("finished")), "auto": bool(req), "ask": (ap.get("ask") or None) if wait else None,
            "trial": ap.get("trial") or None, "notes": _notes(proj), "times": _times(ap)}


def _built(saved: dict) -> bool:
    """The last render has its video, whole or without the scenes that could not be shot."""
    return bool(saved.get("video") and (saved.get("complete") or saved.get("failed")))


NOTES = {"lyrics_error": "script", "draw_error": "cast", "places_error": "places", "frames_error": "frames", "extend_error": "frames",
         "faces_error": "shoot"}   # clip_api.note's keys and the steps they are said at


def _notes(proj: dict) -> dict:
    """{step: why} - what a stage could not do without stopping the video (clip_api.note), while it is still so: a
    portrait, a place or a frame made since takes its note off."""
    from . import frames
    plan = proj.get("plan") or {}
    said = {**((proj.get("autopilot") or {}).get("notes") or {}), **{k: v for k, v in (plan.get("clip") or {}).items() if k in NOTES}}
    cast = plan.get("cast") or []
    gone = {"draw_error": lambda: all(prompts.has_photo(c) for c in (cast[:1] if plan.get("clip") else cast)),
            "places_error": lambda: bool(plan.get("places")) and all(x.get("photo") for x in plan["places"]),
            "frames_error": lambda: all(s.get("start_photo") for s in plan.get("scenes") or [] if frames.auto_draw(plan, s))}
    out: dict = {}
    for k, step in NOTES.items():
        if said.get(k) and not (k in gone and gone[k]()):
            out[step] = "; ".join(x for x in (out.get(step), str(said[k])) if x)
    return out


def _times(ap: dict) -> Optional[dict]:
    """What the autopilot promised and what it took, in seconds, all its stages together: {promised, actual}."""
    rows = [x for x in (ap.get("times") or {}).values() if x.get("actual")]
    if not rows or not ap.get("finished"):
        return None
    return {"promised": round(sum(x.get("promised") or 0 for x in rows)), "actual": round(sum(x["actual"] for x in rows))}


def left(proj: dict, est: Optional[dict] = None) -> dict:
    """What «Продолжить» makes, the project as it is now: `places` (ids: the pictures older than their words), `frames`
    (scene indices: drawn from an older place or portrait, in those places, or not drawn at all because the stage could
    not), `reshoot` (shot, but not as the storyboard is now or from such a frame), `shoot` (all to shoot, those
    included), `montage` (the video is to be assembled again), `seconds` with the `spare` in them, `unwritten` scenes,
    `heroes` whose portrait is older than their words (nobody draws them by itself: said, not done) and `again` -
    something made before is made anew. `drawn`: how many frames there are; `redraw`: those of `frames` that have a picture now."""
    from . import frames, places, storyboard
    plan = proj.get("plan") or {}
    scenes = plan.get("scenes") or []
    out = {"places": [], "frames": [], "reshoot": [], "shoot": [], "montage": False, "seconds": 0, "spare": 0, "rough": False,
           "unwritten": sum(1 for s in scenes if not prompts.is_written(s)), "heroes": 0, "again": False, "drawn": 0, "redraw": []}
    if not scenes:
        return out
    ap = autopilot.standing(proj.get("autopilot"))
    done = ap.get("done") or []
    old_pl = [] if plan.get("places_off") else [
        x["id"] for x in plan.get("places") or [] if x.get("stale") and (x.get("drawn") or (x.get("photo") or "").startswith(places.PREFIX))]
    drawable = [s for s in scenes if frames.auto_draw(plan, s)]
    drawn = [s for s in drawable if (s.get("start_photo") or "").startswith(frames.PREFIX)]
    keep = storyboard.kept(proj)
    old_fr = [s for s in drawn if render.sid(s) not in keep and (frame_stale(plan, s)
              or (old_pl and (s.get("frame") or {}).get("place") and (places.of_scene(plan, s) or {}).get("id") in old_pl))]
    # not drawn: the stage has not got to them yet, or could not and says so; a frame the user took off stays off
    note = (plan["clip"] if isinstance(plan.get("clip"), dict) else ap.get("notes") or {}).get("frames_error")
    missing = [s for s in drawable if not s.get("start_photo")] if note or "frames" not in done else []
    if (old_fr or missing or old_pl) and "frames" in done and picture.edit_problem():   # it would only fail again
        old_pl, old_fr, missing = [], [], []
    if est is None:
        est = render.preview(proj)
    ids, states = est.get("ids") or [], est.get("scenes") or []
    cached, stale = _shots(proj, est)
    redrawn = {s["id"] for s in [*old_fr, *missing] if s.get("id")}
    again: set = set()   # shot from a frame that will be new, and what goes on from such a shot
    for s in scenes:
        src = prompts.from_of(plan, s)
        if s.get("id") in redrawn or (src is not None and src.get("id") in again):
            again.add(s.get("id"))
    index = {s.get("id"): s["index"] for s in scenes}
    reshoot = sorted(index[x] for x in stale | (again & cached) if x in index)
    to_shoot = {index[x] for x, st in zip(ids, states) if st == "shoot" and x in index}
    extra = [i for i in reshoot if i not in to_shoot]
    shoot = sorted(to_shoot | set(reshoot))
    secs = (est.get("seconds") or 0) + len(extra) * (est.get("per_scene") or 0)
    share = (est.get("spare") or 0) / max(1, est.get("seconds") or 1) if to_shoot else autopilot.timings.spare(
        videomodels.shooter(videomodels.of(proj["settings"])).id)[0]
    spare = round(secs * share) if shoot else 0
    saved = (proj.get("renders") or {}).get(_q(proj)) or {}
    fr = sorted(s["index"] for s in [*old_fr, *missing])
    montage = not saved.get("complete") or not saved.get("video") or bool(shoot or est.get("remix") or est.get("reedit") or est.get("refinish"))
    return {**out, "places": old_pl, "frames": fr, "reshoot": reshoot, "shoot": shoot, "montage": montage, "drawn": len(drawn),
            "redraw": sorted(s["index"] for s in old_fr),
            "seconds": round((secs + spare if montage else 0) + (places.estimate(len(old_pl)) if old_pl else 0) + (frames.estimate(len(fr)) if fr else 0)),
            "spare": spare, "rough": bool(est.get("rough")),
            "heroes": sum(1 for c in plan.get("cast") or [] if c.get("photo_stale") and prompts.has_photo(c)),
            "again": bool(old_pl or old_fr or reshoot)}


@router.get("/api/projects/{pid}/autopilot/left")
def project_left(pid: str):
    """What «Продолжить» will make again and shoot, and how long it takes (left): shown before it is pressed."""
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    return left(proj)


@router.get("/api/projects/{pid}/flow")
def project_flow(pid: str):
    """The six steps of the video's screen: their states and facts (state)."""
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    return state(proj)


class Stops(BaseModel):
    stops: str = Field(..., max_length=8)


@router.put("/api/projects/{pid}/autopilot")
def set_stops(pid: str, body: Stops):
    """«Останавливаться» on the video's screen: the level the next «Продолжить» / «Дальше» goes with (the saved
    request's `stops`; a job running now keeps its own)."""
    if body.stops not in autopilot.STOPS:
        raise HTTPException(400, i18n.L(f"Неизвестный режим остановок «{body.stops}»: один из {', '.join(autopilot.STOPS)}", f"Unknown stops mode «{body.stops}»: one of {', '.join(autopilot.STOPS)}"))
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    st = proj.get("autopilot") or {}
    if not st.get("req"):
        raise HTTPException(400, i18n.L("Этот ролик сделан не «Сделать ролик»", "This video was not made by «Make the video»"))
    st["req"] = {**st["req"], "stops": body.stops, "ask": body.stops != "never"}
    proj["autopilot"] = st
    projects.save(proj)
    return state(proj)


class Edit(BaseModel):
    settings: Optional[dict] = None   # aspect, video_model, quality; delivery / look / look_own - as PUT takes them
    pick: Optional[dict] = None       # {"cast": i, "file": a try}: the casting's «Выбрать» (PUT /cast/{i}/pick)
    actor: Optional[dict] = None      # {"cast": i, "id": an actor}: «Заменить актёра» (POST /cast/{i}/actor)
    refresh: Optional[int] = None     # hero i: «Обновить из Библиотеки» (POST /cast/{i}/refresh)


def _library_member(proj: dict, i: int, aid: str) -> dict:
    """Hero i as a copy of actor `aid` would be, its pictures pointed at where they are in the Library (an absolute path:
    the project's folder joined to it stays it) - nothing copied."""
    from . import actors, cast_lib
    base = cast_lib.check_actor(proj, i, aid)
    c, full, face = actors.member_data(aid, base)
    if full:
        c["photo"] = str(full)
    if face:
        c["face"] = str(face)
    return c


def _apply(proj: dict, e: Edit) -> dict:
    """The edit on a copy, as the server would make it (nothing saved, no file touched)."""
    from . import cast_lib, hero, story
    cur = copy.deepcopy(proj)
    if e.actor is not None or e.refresh is not None:
        cast = (cur.get("plan") or {}).get("cast") or []
        i = e.actor.get("cast") if e.actor is not None else e.refresh
        if not isinstance(i, int) or not 0 <= i <= len(cast) or (e.refresh is not None and i == len(cast)):
            raise HTTPException(404, i18n.L("Нет такого героя", "No such character"))
        aid = str((e.actor or {}).get("id") or "") if e.actor is not None else str(cast[i].get("actor") or "")
        cast_lib.put_member(cur["plan"], i, _library_member(cur, i, aid), keep_voice=e.refresh is not None)
        cur["plan"] = check.plan(cur["plan"])
    if e.settings:
        st = e.settings
        keep = {k: st[k] for k in ("aspect", "video_model", "quality") if k in st}
        if keep.get("quality", "draft") not in graphs.QUALITY_MP or keep.get("aspect", "16:9") not in graphs.ASPECTS:
            raise HTTPException(400, i18n.L("Неизвестное качество или формат кадра", "Unknown quality or frame format"))
        if "video_model" in keep and not videomodels.offered(keep["video_model"]):
            raise HTTPException(400, i18n.L("Неизвестная модель", "Unknown model"))
        cur["settings"].update(keep)
        if any(k in st for k in ("delivery", "look", "look_own")):
            story.change_look(cur, st)
    if e.pick:
        i = e.pick.get("cast")
        cast = (cur.get("plan") or {}).get("cast") or []
        if not isinstance(i, int) or not 0 <= i < len(cast):
            raise HTTPException(404, i18n.L("Нет такого героя", "No such character"))
        try:
            hero.pick(cur, i, str(e.pick.get("file") or ""))
        except Exception as ex:  # noqa: BLE001 - EngineError: no such try
            raise HTTPException(404, str(ex)) from ex
        cur["plan"] = check.plan(cur["plan"])
    return cur


def cost(proj: dict, e: Edit) -> dict:
    """What the edit makes old and what bringing the video up to date then takes: {reshoot: [scene numbers shot now and
    shot again after], frames: [scene numbers whose drawn frame will be old], montage: the assembled video is built
    again, seconds: the shooting (and the frames) at this machine's speed, nothing: the edit costs nothing}."""
    if not (proj.get("plan") or {}).get("scenes"):
        return {"reshoot": [], "frames": [], "montage": False, "seconds": 0, "nothing": True}
    after = _apply(proj, e)
    q = _q(after)
    was = render.preview(proj, q)
    now = render.preview(after, q)
    was_cached, _ = _shots({**proj, "settings": {**proj["settings"], "quality": q}}, was)
    now_cached, _ = _shots(after, now)   # a scene from a frame the edit makes old counts as shot again
    # the frames the edit makes old (a pick: the ones with that hero, hero._set_photo marks them)
    from . import frames as fr
    old_before = {s.get("id") for s in proj["plan"]["scenes"] if frame_stale(proj["plan"], s)}
    old_frames = [s["index"] for s in after["plan"]["scenes"] if frame_stale(after["plan"], s) and s.get("id") not in old_before]
    ids = [s.get("id") for s in after["plan"]["scenes"]]
    reshoot = [k + 1 for k, sid in enumerate(ids) if sid in was_cached and sid not in now_cached]
    saved = (proj.get("renders") or {}).get(q) or {}
    montage = _built(saved) and bool(reshoot or now.get("remix") or now.get("reedit") or now.get("refinish"))
    extra = (len(reshoot) - len([k for k in reshoot if now["scenes"][k - 1] == "shoot"])) * (now.get("per_scene") or 0)
    secs = (now.get("seconds") or 0) + extra + (fr.estimate(len(old_frames)) if old_frames else 0)
    return {"reshoot": reshoot, "frames": [k + 1 for k in old_frames], "montage": montage, "seconds": round(secs) if (reshoot or old_frames or montage) else 0,
            "nothing": not (reshoot or old_frames or montage), "quality": q}


@router.post("/api/projects/{pid}/flow/cost")
def project_cost(pid: str, body: Edit):
    """«Что переснимется» before an edit is made (cost)."""
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    return cost(proj, body)
