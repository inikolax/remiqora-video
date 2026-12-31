"""«Сделать ролик» (the home's «Что снимаем?»): the whole video in one job, the existing stages run with defaults one
after another. From a song («Песня → клип»): the words (song.py), the clip's project and its writer
(clip_api.start_clip), the hero's portrait (hero.py), the places and the scenes' frames (clip_api.group_places /
draw_places / draw_frames), the shooting with its checks and retakes, the assembly and the 1080p (render.run). From text
(a story): the idea screen's project and writer (story.py) instead of the first two, then the same stages. Where the
screens ask the user, it picks: the likest of the tries drawn from the user's photo (SFace), without a photo the first
try with one face; every frame the writer would draw.

«Останавливаться и спрашивать меня» (`stops`, STOPS; the older `ask` maps on it). A stop ENDS the job: the queue is free,
the project says where it stands (project["autopilot"]: paused, stage) and waits for as long as it takes, a restart
included; «Дальше» is POST /api/projects/{pid}/autopilot. «На ключевых шагах» - two stops: «Выберите героя» after the
hero's tries (`ask`: the tries and the one it would take; the pick by POST .../autopilot/answer, a plain «Дальше» takes
the marked one) and «Раскадровка» after the frames, before anything is shot (stage "storyboard", its own page
#/p/{pid}/storyboard). «На каждом шаге» adds a pause after every step (pause_before). «Пробная сцена» is no stop but a
button there: POST .../autopilot/trial, a job of its own.

The job is kind "autopilot"; job.progress["auto"] says the stage it is at and every stage's estimate (the bar is one
for all of them), the rest of job.progress is the stage's own (the frames, the render's scenes - the video screen shows
it). The project keeps project["autopilot"]: what was asked, the stages done, the stage that failed and why - so
«Продолжить» goes on from there, after a restart too - and `times`, what every stage was promised to take and took.
«Продолжить» goes by fact, not only by the stages done: what became old since (a place, a frame, a shot - flow.left) is
made again; the page shows it first (GET .../autopilot/left). A stop keeps what is done. The result is an ordinary
project: everything can be changed and shot again on its screens. A project saved by an earlier version, waiting in its
minute-long stop or paused before the trial scene, is read by standing().
"""
from __future__ import annotations

import asyncio
import copy
import random
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from . import actors, clip_api, config, i18n, jobs, looks, photo_extend, picture, projects, render, shotcheck, song, story, sysinfo, timings, videomodels
from .engine import graphs
from .engine.comfy import COMFY, EngineError, Interrupted
from .llm import client as llm
from .planner import check, grid, prompts

router = APIRouter()

STAGES = ("words", "write", "hero", "places", "frames", "storyboard", "render")
NAMES = {"words": ("слова песни", "the song's words"), "write": ("сценарий", "the script"), "hero": ("герой", "the hero"),
         "places": ("места", "the places"), "frames": ("кадры сцен", "the scenes' frames"), "storyboard": ("раскадровка", "the storyboard"),
         "trial": ("пробная сцена", "the trial scene"),   # a stage until 2026-12-31
         "render": ("съёмка и склейка", "shooting and assembly")}
BEST = 60.0       # «лучшая минута»: this long, holding the first chorus
LEAD = 25.0       # ... from this long before the chorus (the verse's end leads into it)
DROP_BUILD_BARS, DROP_BARS = 3, 8   # «drop» window (the beat clip, app/beatedit.py): bars of build before the riser bar, bars of the drop
TRIES = 3         # the hero's tries
FACE_ROUNDS = 2   # after the shooting: rounds of reshooting the scenes whose face is not the hero's (audit)
# the shot plan the writer is asked for (in a trial it held the face where the autopilot's
# first clips did not: 9 of 13 scenes singing, 4 without a face, two places, the singers pushing in or orbiting)
PLAN_HINT = "Shot plan: the singing scenes are spread over at least two different places."
# this share of the scenes are inserts without a face, fixed before the writer (clip_api: faceless). 0.5 till 2026-12-10:
# a clip with a singing actor showed her in 5 scenes of 11 (night trials) - now about two scenes of three are hers
FACELESS = 0.3
STORY_SECONDS = 30.0
ASSEMBLY = 60.0   # the render's assembly, mixing and 1080p on top of the scenes (the route's «Монтаж»)
IDEA_CLIP = 600   # a clip's idea is one line; a story's may be a page (story.NewProject)

# «Поняли так»: what the home's box makes of what it was given (the page's lib/home.ts says the same)
WHATS = ("clip", "clip_hero", "story", "story_hero", "story_start", "beat")


HERO_WHATS = ("clip_hero", "story_hero", "story_start")   # the kinds whose heroes may be library actors (`actors`)

# «Останавливаться и спрашивать меня» (`stops`), the home's one choice instead of «Пошагово» and «Спрашивать меня»:
#   never - the whole video by itself, no stop;
#   key   - the key stops (the default, on the page too): «Выберите героя» after the hero's tries (only when a hero is
#           drawn - Library actors come ready) and «Раскадровка» before the shooting; each waits as long as it takes;
#   every - those stops, and the job ends after every step of the six (FLOW) with the project «на паузе»: the user
#           looks and edits on the project's screen and «Дальше» (POST /api/projects/{pid}/autopilot) runs the next step.
#           What «Пошагово» did, on the same request.
# The older `ask` maps on it: true - key, false - never.
STOPS = ("never", "key", "every")

# The six steps the home's ribbon and the video's screen show, and the server's stages under each (the page's twin of
# this table is frontend/src/lib/flow.ts FLOW; tools/test_flow.py holds them equal). «Съёмка» holds the stop before it
# (and the trial scene of the older projects) and the shooting; «Монтаж» is the render's assembly, mixing and 1080p (its share of «render», ASSEMBLY).
FLOW = (("script", ("words", "write")), ("cast", ("hero",)), ("places", ("places",)), ("frames", ("frames",)),
        ("shoot", ("storyboard", "trial", "render")), ("edit", ()))
FLOW_OF = {stage: step for step, stages in FLOW for stage in stages}


def understand(has_song: bool, has_photo: bool, text: str, has_actors: bool = False) -> str:
    """A song -> a clip (a photo or library actors too: with this hero); actors -> the heroes of a story (a photo with
    them is its first frame); a photo -> the hero of a story (the text its idea, or the writer's own), text -> a story;
    nothing given -> ""."""
    if has_song:
        return "clip_hero" if has_photo or has_actors else "clip"
    if has_actors:
        return "story_start" if has_photo else "story_hero"
    if has_photo:
        return "story_hero"
    return "story" if len(text.strip()) >= 3 else ""


def misfit(what: str, has_song: bool, has_photo: bool, text: str, has_actors: bool = False) -> Optional[str]:
    """Why `what` («Не так? Изменить») can't be made of what was given; None - it can. Library actors are the heroes of
    clip_hero / story_hero / story_start (another kind leaves them out); a photo beside them can only start a story."""
    if what not in WHATS:
        return i18n.L(f"Неизвестно, что снимать: {what}", f"Unknown kind of video: {what}")
    if what == "beat":
        return None if has_song else i18n.L("Для бит-клипа нужна песня", "A beat clip needs a song")
    if what.startswith("clip") and not has_song:
        return i18n.L("Для клипа нужна песня", "A clip needs a song")
    if has_actors and has_photo and what in ("clip_hero", "story_hero"):
        return (i18n.L("Актёр и фото героя вместе нельзя: уберите фото или актёра",
                       "An actor and a hero photo together are not possible: remove the photo or the actor") if what == "clip_hero" else
                i18n.L("С актёрами фото может быть только первым кадром: выберите «Первый кадр» или уберите фото",
                       "With actors a photo can only be the first frame: choose «First frame» or remove the photo"))
    if what == "story_start" and not has_photo:
        return i18n.L("Нужно фото", "A photo is needed")
    if what in ("clip_hero", "story_hero") and not (has_photo or has_actors):
        return i18n.L("Нужно фото", "A photo is needed")
    if what == "story" and len(text.strip()) < 3:
        return i18n.L("Напишите идею", "Write an idea")
    return None


class Autopilot(BaseModel):
    song: Optional[str] = None            # a clip's song (the song library); none - a story from text
    what: str = Field("auto", max_length=20)   # WHATS, or auto - understand()
    photo: Optional[str] = None           # the hero's photo (a name from /api/frames)
    idea: str = Field("", max_length=4000)  # a clip: one line, the idea or the mood; a story: the idea
    mode: str = "auto"                    # a story: who is in the frame (grid.MODES); auto - story.people_of(the idea)
    delivery: str = Field("auto", max_length=40)   # «Подача» (looks.DELIVERIES); auto - the writer picks
    look: str = Field("auto", max_length=40)       # «Вид» (looks.LOOKS, a saved «my_…»); auto - the writer picks
    look_own: str = Field("", max_length=600)      # «Свой вид»
    hero_text: str = Field("", max_length=1200)    # a story: «Герой своими словами» (cast 1, the writer puts it into English)
    hero_kind: str = "person"                      # person | animal | robot | creature
    aspect: str = "16:9"
    length: str = "whole"                 # a clip: whole | best (the best ~1 minute) | own (from `start`, `seconds` long)
    start: float = Field(0, ge=0)         # own: where the piece begins (snapped to a bar, clip.fragment)
    video_model: str = ""                 # "" - a clip: videomodels.clip_default(), a story: videomodels.default()
    model: Optional[str] = None           # the writer
    quality: str = "final"
    seconds: Optional[float] = Field(None, ge=5, le=grid.MAX_SECONDS)   # a clip's own piece / best (tests); a story's length
    stops: str = Field("", max_length=8)  # STOPS; "" - from `ask` (none given: key)
    ask: Optional[bool] = None            # the older «Спрашивать меня»; after validation: stops != "never" (the stages read it)
    # «Ещё настройки»: what runs (the defaults are everything, as before the switches)
    script: str = "writer"                # writer | own: «пишу сам» - the scenes cut and the board opened, nothing more runs
    hero: bool = True                     # the hero's portrait is drawn (Krea / Klein from the photo); off - text or the photo as it is
    frames: bool = True                   # the scenes' start frames are drawn (FLUX.2 Klein); forced on by a look that needs them
    places: bool = True                   # «Места»: the places painted first (only with the frames)
    # «Бит-клип» (what == "beat", app/beat_clip.py): the faceless hero's preset, the genre preset (auto - by the tempo), the pictures' model
    hero_preset: str = Field("chrome", max_length=20)
    # the beat hero in the user's words: `hero_text` (shared with a story's «Герой своими словами») adds details to the preset,
    # or is the hero alone when `hero_own` («Свой герой»); `hero_face_hidden` (own hero only) off lets the hero show a face
    hero_own: bool = False
    hero_face_hidden: bool = True
    genre: str = Field("auto", max_length=20)
    picture_model: str = Field("krea2", max_length=20)
    # the heroes from the shared actor library: ids, cast order (the first is the main hero), at most actors.MAX_CAST
    # (a clip: actors.MAX_CLIP); only for HERO_WHATS - their looks and approved pictures, no hero stage for them
    actors: list[str] = []
    # the Library items (app/items.py): ids in the user's order, at most items.MAX_ITEMS, each with a photo - the clothes
    # are worn by the first hero, the props are shown where the scenes name them; alone they make no video
    items: list[str] = []
    # the home's other settings, kept by the project as «Расписать сцены» / «Расписать клип» keep them: the video's LoRA,
    # the pictures' LoRA ({"krea": [...], "flux2": [...]}), a story's music in words (a clip's music is its song)
    loras: list[dict] = []
    pic_loras: dict = {}
    music: str = Field("", max_length=300)

    @model_validator(mode="after")
    def _stops(self):
        if not self.stops:
            self.stops = "never" if self.ask is False else "key"
        elif self.stops not in STOPS:
            raise ValueError(i18n.L(f"Неизвестный режим остановок «{self.stops}»: один из {', '.join(STOPS)}", f"Unknown stops mode «{self.stops}»: one of {', '.join(STOPS)}"))
        self.ask = self.stops != "never"
        return self


def name(stage: str) -> str:
    if stage in NAMES:
        return i18n.L(*NAMES[stage])
    from . import beat_clip
    return beat_clip.name(stage)


def what_of(req: Autopilot) -> str:
    """The kind the request makes. Library actors given make it a kind with heroes: «История» / «Клип» remembered
    on the page would drop them and draw a hero of the studio's own (2026-12-10, «Танцует лезгинку»)."""
    w = req.what if req.what in WHATS else understand(bool(req.song), bool(req.photo), req.idea, bool(req.actors)) or "story"
    if req.actors and w in ("story", "clip"):
        w = f"{w}_hero"
    return w


def beat_misfit(req: Autopilot) -> Optional[str]:
    """A beat clip is shot with a faceless hero of its own and has no frames to put things in: Library actors or items
    sent with it are refused, not dropped (2026-12-10 home audit)."""
    if what_of(req) != "beat":
        return None
    if req.actors:
        return i18n.L("В бит-клипе свой безликий герой: актёры из Библиотеки в нём не снимаются — уберите их или выберите клип",
                      "A beat clip has a faceless hero of its own: Library actors do not play in it — remove them or choose a clip")
    if req.items:
        return i18n.L("В бит-клипе нет кадров для предметов из Библиотеки: уберите их или выберите клип",
                      "A beat clip has no frames for Library items: remove them or choose a clip")
    return None


def story_misfit(req: Autopilot, script: bool = True) -> Optional[str]:
    """A story's own choices that cannot work together, said instead of dropped (2026-12-10 home audit): «Кто в кадре:
    никого» throws away a hero photo and «Герой своими словами» (the writer neither describes nor casts them); «Пишу
    сам» opens an empty storyboard, which has no place for them either. Library actors set who is in the frame
    themselves (story.check_form), so neither applies to them. `script` off: the canvas (graph_io.from_home), which
    writes nothing and keeps the photo and the words as «Герой» nodes whatever the script choice."""
    what = what_of(req)
    if what.startswith("clip") or what == "beat" or with_actors(req):
        return None
    hero_photo = what == "story_hero" and bool(req.photo)
    words = bool(req.hero_text.strip())
    if req.mode == "none" and (hero_photo or words):
        return (i18n.L("«Кто в кадре: без людей» и фото героя вместе нельзя: выберите «По идее» или сделайте фото первым кадром",
                       "«Who's in the frame: No people» and a hero photo do not go together: choose «From the idea» or make the photo the first frame")
                if hero_photo else
                i18n.L("«Кто в кадре: без людей» и «Герой своими словами» вместе нельзя: выберите «По идее» или уберите героя",
                       "«Who's in the frame: No people» and «Hero in your own words» do not go together: choose «From the idea» or remove the hero"))
    if script and req.script == "own" and (hero_photo or words):
        return (i18n.L("«Сцены пишет: я сам» даёт пустую раскадровку: фото героя в неё не попадёт — сделайте фото первым кадром, уберите его или оставьте сценариста",
                       "«Scenes written by: me» gives an empty storyboard: the hero photo would not get into it — make the photo the first frame, remove it or keep the writer")
                if hero_photo else
                i18n.L("«Сцены пишет: я сам» даёт пустую раскадровку: «Герой своими словами» в неё не попадёт — уберите героя или оставьте сценариста",
                       "«Scenes written by: me» gives an empty storyboard: «Hero in your own words» would not get into it — remove the hero or keep the writer"))
    return None


def with_actors(req: Autopilot) -> bool:
    """The request's heroes are library actors (a kind that has heroes, and actors given)."""
    return bool(req.actors) and what_of(req) in HERO_WHATS


def is_clip(req: Autopilot) -> bool:
    return what_of(req).startswith("clip")


def needs_frame(look_id: str) -> bool:
    """The look draws every scene's start frame (looks `needs_frame`, when this build has the field; a saved «my_…» look
    takes its base's)."""
    x = looks.LOOKS.get(look_id)
    if x is None and look_id:
        x = looks.LOOKS.get((looks.mine_of(look_id) or {}).get("base") or "")
    return bool((x or {}).get("needs_frame"))


def stages_of(req: Autopilot) -> tuple[str, ...]:
    """The stages this request runs: a story has no song's words; the storyboard's stop only when the user is asked; «пишу
    сам» stops at the cut scenes (the board opens); the switches drop the hero, the places and the frames."""
    if what_of(req) == "beat":
        from . import beat_clip
        return beat_clip.STAGES
    if req.script == "own":
        return tuple(x for x in STAGES[:2] if x != "words" or is_clip(req))
    frames = req.frames or needs_frame(req.look)
    # library actors: their pictures are approved already - nothing for the hero stage to draw
    skip = {"hero": not req.hero or with_actors(req), "frames": not frames, "places": not (frames and req.places)}
    if what_of(req) == "story_start":
        skip.update({k: skip.get(k) or v for k, v in photo_start_skips(req).items()})
    return tuple(x for x in STAGES if (x != "words" or is_clip(req)) and (x != "storyboard" or req.ask) and not skip.get(x))


def photo_start_skips(req: Autopilot) -> dict[str, bool]:
    """«Оживить фото» (story_start): the user's photo is the first frame (never drawn over: frames.auto_draw) and the
    hero's picture. The hero's portrait is not drawn when the photo is the only hero (the later scenes' frames take the
    face from the photo itself, as when no try is like enough); the places and the frames - when the story is one chain
    (the photo's scene and its continuations: no other scene starts from a picture). 2026-12-10, test 02: both ran for a
    10 s video, ~45 s for nothing."""
    cast = list(req.actors) if with_actors(req) else []
    mode = story.mode_of_actors(len(cast)) if cast else story.people_of(req.idea, True) if req.mode == "auto" else req.mode
    try:
        news = sum(1 for s in grid.grid(req.seconds or STORY_SECONDS, mode, videomodels.card(req.video_model).grid_seconds) if s.kind == "new")
    except ValueError:   # an unknown mode: _check says so
        return {}
    one = news <= 1
    return {"hero": one or mode != "several", "places": one, "frames": one}


def pause_before(req: Autopilot, stages: tuple[str, ...], stage: str, done: list[str]) -> Optional[str]:
    """«На каждом шаге»: the stage that waits for the user's «Дальше» once `stage` is done - the next one still to run,
    when it belongs to another of the six steps (the song's words and the script are one step, so are the storyboard's
    stop and the shooting). None: go on (another level, a beat clip, the last stage)."""
    if req.stops != "every" or what_of(req) == "beat":
        return None
    rest = [x for x in stages[stages.index(stage) + 1:] if x not in done]
    return rest[0] if rest and FLOW_OF.get(rest[0]) != FLOW_OF.get(stage) else None


def stops_at(req: Autopilot) -> list[str]:
    """The steps (FLOW) the studio stops at for this request, the marks on the home's ribbon: key - «Состав» when a
    hero is drawn (its pick), «Съёмка» (the storyboard before it); every - those and every step that has one after it."""
    if what_of(req) == "beat" or req.stops == "never":
        return []
    stages = stages_of(req)
    at = {FLOW_OF[x] for x in stages if x in ("hero", "storyboard")}
    if req.stops == "every":
        at |= {FLOW_OF[x] for x in stages if pause_before(req, stages, x, [])}
    return [step for step, _ in FLOW if step in at]


def drop_at(sid: str) -> float:
    """Where the song's drop starts, in song seconds, on a beat: the first chorus by the words (the lines sung twice), else
    the first part the sound calls a drop, else the beat nearest to a third of the song."""
    a = song.analysis(sid)
    chorus = song.chorus_spans(song.lines(sid))
    at = chorus[0][0] if chorus else next((x.start for x in a.sections if x.kind == "drop"), None)
    if at is None:
        at = a.duration / 3
    return min(a.beats, key=lambda b: abs(b - at)) if a.beats else float(at)


def window(sid: str, length: str, seconds: Optional[float] = None, start: float = 0.0) -> tuple[float, float]:
    """(start, seconds) of the song the clip takes: the user's own piece, the whole song, a minute (`seconds`, when
    given) holding the first chorus (the lines sung twice); no chorus - from the first sung line, no words - before the
    first loud part. «drop» (the beat clip): the drop (drop_at) with one bar more than the build before it and one bar
    more than the drop after it - the bars the beat renderer cuts."""
    a = song.analysis(sid)
    if length == "drop":
        at = drop_at(sid)
        t0 = max(0.0, at - 4 * (DROP_BUILD_BARS + 1) * a.beat_s)
        return round(t0, 3), round(min(4 * (DROP_BUILD_BARS + DROP_BARS + 2) * a.beat_s, a.duration - t0), 3)
    if length == "own":   # clip.fragment snaps it to a bar and moves a piece past the end back
        return round(min(start, a.duration), 3), round(min(seconds or BEST, a.duration), 3)
    want = seconds or BEST
    if (length != "best" and not seconds) or a.duration <= want + 15:
        return 0.0, round(a.duration, 3)
    lead = min(LEAD, want * 0.4)
    ls = song.lines(sid)
    chorus = song.chorus_spans(ls)
    loud = next((x.start for x in a.sections if x.kind == "drop"), None)
    start = (chorus[0][0] - lead if chorus else ls[0]["start"] - 2.0 if ls else loud - lead if loud is not None
             else (a.duration - want) / 2)
    return round(max(0.0, min(start, a.duration - want)), 3), want


def _clip_req(req: Autopilot, start: float, seconds: float) -> clip_api.NewClip:
    """The clip's form as «Клип из песни» would send it: one hero (from the photo, or the writer's), the writer's story,
    every scene written; the words, the portrait, the places and the frames are the autopilot's own stages."""
    return clip_api.NewClip(song=req.song, start=start, seconds=max(4.0, seconds), idea=f"{req.idea.strip()} {PLAN_HINT}".strip(), mode="one", aspect=req.aspect,
                            photo=req.photo, model=req.model, video_model=req.video_model, sing_model="auto", lyrics=False,
                            draw_singer=False, frames=False, places=False, look="photo" if req.photo else "writer",
                            story="writer", scenes="none" if req.script == "own" else "all", faceless=0 if req.script == "own" else FACELESS,
                            delivery=req.delivery, look_id=req.look, look_own=req.look_own,
                            actors=list(req.actors) if with_actors(req) else [], items=list(req.items), loras=list(req.loras), pic_loras=dict(req.pic_loras))


def _story_req(req: Autopilot) -> story.NewProject:
    """The idea screen's form for a story: the photo as the hero (or the first frame), no idea - one about the person
    in the photo."""
    what = what_of(req)
    cast = list(req.actors) if with_actors(req) else []
    names = ", ".join(n for n in actors.names_of(cast) if n) if cast else ""
    idea = req.idea.strip() or (i18n.L(f"Короткая история с героями: {names}", f"A short story with: {names}") if names
                                else i18n.L("Короткая история о человеке с фото", "A short story about the person in the photo")
                                if req.photo else "")
    mode = story.mode_of_actors(len(cast)) if cast else story.people_of(idea, bool(req.photo)) if req.mode == "auto" else req.mode
    return story.NewProject(idea=idea, seconds=req.seconds or STORY_SECONDS,
                            mode=mode, aspect=req.aspect,
                            delivery=req.delivery, look=req.look, look_own=req.look_own,
                            photo=req.photo if what in ("story_hero", "story_start") else None, photo_start=what == "story_start",
                            hero_text=req.hero_text, hero_kind=req.hero_kind,
                            model=req.model, video_model=req.video_model, actors=cast, items=list(req.items),
                            music=req.music, loras=list(req.loras), pic_loras=dict(req.pic_loras))


def _check(req: Autopilot, new: bool = True) -> None:
    """What would fail at once: the same checks as «Расписать клип» / «Расписать сцены» and «Снять ролик», before
    anything runs. The request is settled on the way: what it makes, the photo it keeps, the writer. `new` off
    («Продолжить»): a request saved before story_misfit existed goes on as it was started."""
    what = what_of(req)
    if why := misfit(what, bool(req.song), bool(req.photo), req.idea, bool(req.actors)):
        raise HTTPException(400, why)
    req.what = what
    # actors are never dropped: what_of gives a story / a clip with them its hero kind, a beat clip refuses them
    if why := beat_misfit(req) or (story_misfit(req) if new else None):
        raise HTTPException(400, why)
    story.check_actors(req, clip=what.startswith("clip"))   # 400 with the reason; «@Имя» in the idea made plain
    story.check_items(req)   # the same for the Library items
    if what == "beat":
        from . import beat_clip
        return beat_clip.check(req)
    if req.script not in ("writer", "own"):
        raise HTTPException(400, i18n.L(f"Неизвестный сценарий: {req.script}", f"Unknown script choice: {req.script}"))
    req.frames = req.frames or needs_frame(req.look)   # a look that draws every frame can't go without them
    req.places = req.places and req.frames
    if what == "clip" or what == "story":
        req.photo = None   # given, but «Не так? Изменить» said not to use it
    if not what.startswith("clip"):
        req.song = None
    if req.quality not in graphs.QUALITY_MP:
        raise HTTPException(400, i18n.L(f"Неизвестное качество: {req.quality}", f"Unknown quality: {req.quality}"))
    req.video_model = req.video_model or (videomodels.clip_default() if what.startswith("clip") else videomodels.default())
    if not videomodels.offered(req.video_model):
        raise HTTPException(400, i18n.L(f"Неизвестная модель: {req.video_model}", f"Unknown model: {req.video_model}"))
    if missing := videomodels.weights_missing(c := videomodels.card(req.video_model)):
        raise HTTPException(400, videomodels.missing_text(c, missing))
    if what.startswith("clip"):
        try:
            song.public(req.song)
        except EngineError as e:
            raise HTTPException(404, str(e)) from e
        if req.aspect not in graphs.ASPECTS:
            raise HTTPException(400, i18n.L(f"Неизвестный формат кадра: {req.aspect}", f"Unknown frame format: {req.aspect}"))
        if req.length not in ("whole", "best", "own"):
            raise HTTPException(400, i18n.L(f"Неизвестная длина: {req.length}", f"Unknown length: {req.length}"))
        if len(req.idea) > IDEA_CLIP:
            raise HTTPException(400, i18n.L(f"Идея клипа — одна строка, до {IDEA_CLIP} знаков", f"A clip's idea is one line, up to {IDEA_CLIP} characters"))
        try:
            model = llm.find(req.model)
        except llm.LLMError as e:
            raise HTTPException(400, str(e)) from e
        if req.photo:
            if Path(req.photo).name != req.photo or not (config.COMFY_INPUT / req.photo).exists():
                raise HTTPException(400, i18n.L("Фото не найдено, загрузите его снова", "Photo not found, upload it again"))
            if not model.mmproj:
                raise HTTPException(400, i18n.L(f"Модель {model.name} не видит картинок: выберите другую или уберите фото",
                                                f"Model {model.name} can't see pictures: choose another one or remove the photo"))
        story.eyes_for_actors(req.actors, model)
    else:
        model = story.check_new(_story_req(req))
    if issues := COMFY.problems():
        raise HTTPException(400, "; ".join(issues))
    req.model = model.id   # «Продолжить» writes with the same one


def standing(st: Optional[dict]) -> dict:
    """project["autopilot"] as this version reads it (a copy; nothing is saved by reading). Until 2026-12-31 a stop was a
    running job's wait of a minute: a restart in it left `ask` with no pause - the hero's pick waits as it does now, the
    trial scene shot and asked about is the storyboard's stop; «на каждом шаге» paused before "trial" the same. A
    project past them does not stop at the storyboard again."""
    st = dict(st or {})
    if not st or st.get("finished") or (st.get("req") or {}).get("what") == "beat":
        return st
    ask = st.get("ask") or {}
    if ask.get("kind") == "hero" and not st.get("paused"):
        st.update(stage="hero", paused=True, stopped=True)
    elif ask.get("kind") == "trial":
        st.update(stage="storyboard", paused=True, stopped=True, ask=None, trial={"scene": ask.get("scene"), "file": ask.get("file")})
    elif st.get("stage") == "trial":
        st["stage"] = "storyboard"
    done = st.get("done") or []
    if "storyboard" not in done and (st.get("stage") == "render" or "trial" in done or "render" in done):
        st["done"] = [*done, "storyboard"]
    return st


def _busy(pid: str) -> bool:
    return any(j.status in ("queued", "running") and j.kind in ("autopilot", "render", "write") and j.params.get("project") == pid
               for j in jobs.JOBS.values())


def _submit(req: Autopilot, pid: Optional[str], proj: Optional[dict]) -> dict:
    title = (proj or {}).get("name") or (song.public(req.song)["name"] if req.song else req.idea.strip()[:60] or i18n.L("История", "Story"))
    return jobs.submit_task("autopilot", {"song": req.song, "name": title, "project": pid, "what": req.what, "req": req.model_dump()},
                            lambda job: run(job, req, pid), estimate=_estimates(req, proj)[0]).public()


@router.post("/api/autopilot")
def start(req: Autopilot):
    """«Сделать ролик»: one job from the song or the idea to the finished video (run). The project appears in
    job.params once it is made (a clip's after the words: the best minute is found by them)."""
    _check(req)
    return _submit(req, None, None)


@router.post("/api/projects/{pid}/autopilot")
def resume(pid: str):
    """«Продолжить» / «Дальше» / «Снимать»: the autopilot of this project goes on from where it stands - the stage that
    failed or was stopped, or the stop it waits at (a plain «Дальше» at the hero's pick takes the marked try). What
    became old meanwhile is made again on the way (flow.left: the page shows it before this call)."""
    with jobs.submitting(pid):
        return _resume(pid)


def _resume(pid: str, answer: Optional[dict] = None) -> dict:
    """`answer`: the user's word at the stop it stands at ({pick} / {more} / {look}: route `answer`)."""
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    st = standing(proj.get("autopilot"))
    if not st.get("req"):
        raise HTTPException(400, i18n.L("Этот ролик сделан не «Сделать ролик»", "This video was not made by «Make the video»"))
    if _busy(pid):
        raise HTTPException(409, i18n.L("Над этим роликом уже идёт работа", "This video is already being worked on"))
    saved = dict(st["req"])
    if not saved.get("stops") and saved.get("ask") is None:
        saved["stops"] = "never"   # saved before `ask` / `stops`: it never stopped (the default then)
    req = Autopilot(**saved)
    _check(req, new=False)
    if st.get("paused"):
        _go_on(proj, st, answer or {})
    proj["autopilot"] = st
    projects.save(proj)
    return _submit(req, pid, proj)


def _go_on(proj: dict, st: dict, answer: dict) -> None:
    """The stop the project stands at is over: what the user answered goes into the project (not saved here), and the
    stage does not ask again."""
    from . import hero
    ask = st.get("ask") or {}
    if st.get("stage") == "hero" and ask.get("kind") == "hero":
        cast = proj["plan"].get("cast") or []
        if answer.get("more"):
            st.update(paused=False, ask=None)
            return
        # a portrait approved meanwhile in the casting is the user's pick
        own = bool(cast) and cast[0].get("photo") != ask.get("was") and bool(cast[0].get("photo"))
        file = answer.get("pick") or (None if own else ask.get("best"))
        if file and cast:
            try:
                if not answer.get("pick") and not ask.get("photo"):   # the marked one with no single face: the cut to one, as without asking
                    t = next((x for x in cast[0].get("tries") or [] if x["file"] == file), {})
                    if t.get("faces") != 1 and (cut := hero.one_face(proj["id"], 0, file)):
                        cast[0].setdefault("tries", [])
                        if not any(x["file"] == cut["file"] for x in cast[0]["tries"]):
                            cast[0]["tries"].append(cut)
                        file = cut["file"]
                hero.pick(proj, 0, file)
            except EngineError as e:
                raise HTTPException(400, str(e)) from e
            proj["plan"] = check.plan(proj["plan"])
        st["hero_ok"] = True
    elif st.get("stage") == "storyboard":
        done = [x for x in st.get("done") or [] if x != "storyboard"]
        # another look: the frames are drawn in it, and the storyboard is looked at again
        st["done"] = [x for x in done if x != "frames"] if answer.get("look") else [*done, "storyboard"]
        if answer.get("look"):
            story.change_look(proj, answer["look"])
            st["redraw"] = True
    st.update(paused=False, ask=None)


@router.get("/api/autopilot/window")
def song_window(song_id: str, length: str = "whole", seconds: Optional[float] = None, start: float = 0.0):
    """The piece of the song a clip takes («Пошагово» from the home makes the clip with it): {start, seconds}."""
    try:
        song.public(song_id)
    except EngineError as e:
        raise HTTPException(404, str(e)) from e
    if length not in ("whole", "best", "own", "drop"):
        raise HTTPException(400, i18n.L(f"Неизвестная длина: {length}", f"Unknown length: {length}"))
    a, b = window(song_id, length, seconds, max(0.0, start))
    return {"start": a, "seconds": b}


class Answer(BaseModel):
    pick: Optional[str] = Field(None, max_length=80)   # «Выберите героя»: this try
    more: bool = False                    # ... «Попросить других кандидатов»
    go: bool = False                      # «Дальше»: the marked try; at the storyboard - «Снимать»
    hold: bool = False                    # pages before 2026-12-31 held the countdown with it: nothing to hold now
    delivery: Optional[str] = Field(None, max_length=40)   # the storyboard: another look, the style rebuilt
    look: Optional[str] = Field(None, max_length=40)
    look_own: Optional[str] = Field(None, max_length=600)


class Paused(Exception):
    """A stage has something for the user to decide: the job ends here, the project waits with this question."""

    def __init__(self, ask: Optional[dict] = None):
        super().__init__("paused")
        self.ask = ask


@router.post("/api/projects/{pid}/autopilot/answer")
def answer(pid: str, body: Answer):
    """The user's answer at a stop, and the autopilot goes on: the hero picked, or more tries drawn; the storyboard good
    («Дальше» is the same as «Продолжить»), or the look changed (the style rebuilt, the frames drawn again in it and the
    storyboard shown again). -> {ok, job?}"""
    with jobs.submitting(pid):
        try:
            proj = projects.load(pid)
        except projects.NotFound as e:
            raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
        st = standing(proj.get("autopilot"))
        if not st.get("paused") or _busy(pid):
            raise HTTPException(409, i18n.L("Сейчас автопилот ничего не спрашивает", "The autopilot is not asking anything now"))
        ask = st.get("ask") or {}
        looked = {k: v for k, v in body.model_dump().items() if k in ("delivery", "look", "look_own") and v is not None}
        if ask.get("kind") == "hero":
            if body.pick is None and not body.more and not body.go:
                raise HTTPException(400, i18n.L("Выберите героя", "Pick the hero"))
            if body.pick is not None and body.pick not in [t["file"] for t in ask.get("tries") or []]:
                raise HTTPException(400, i18n.L("Нет такой пробы", "No such try"))
            return {"ok": True, "job": _resume(pid, {"pick": body.pick} if body.pick else {"more": True} if body.more else {})}
        if body.hold and not body.go and not looked:
            return {"ok": True}
        if not body.go and not looked:
            raise HTTPException(400, i18n.L("«Дальше» или «Сменить вид»", "«Next» or «Change the look»"))
        if looked and st.get("stage") == "storyboard":
            if not story.change_look(copy.deepcopy(proj), looked):   # the same choice: nothing to draw again, the stop stays
                return {"ok": True}
            return {"ok": True, "job": _resume(pid, {"look": looked})}
        return {"ok": True, "job": _resume(pid)}


class TrialRequest(BaseModel):
    scene: Optional[int] = Field(None, ge=0)   # None: the scene that shows most (trial_scene)


@router.post("/api/projects/{pid}/autopilot/trial")
def trial(pid: str, body: TrialRequest):
    """«Пробная сцена»: one scene shot as the video will shoot it (the same quality and seed: the shooting takes it from
    the cache), a job of its own; where it stands is kept in project["autopilot"]["trial"] = {scene, file}."""
    with jobs.submitting(pid):
        try:
            proj = projects.load(pid)
        except projects.NotFound as e:
            raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
        plan = proj.get("plan") or {}
        i = trial_scene(plan) if body.scene is None else body.scene
        if i is None or i >= len(plan.get("scenes") or []):
            raise HTTPException(404, i18n.L("Нет сцены для пробы", "No scene to try"))
        s = plan["scenes"][i]
        if not prompts.is_written(s):
            raise HTTPException(400, i18n.L(f"Сцена {i + 1} ещё не написана", f"Scene {i + 1} is not written yet"))
        if _busy(pid):
            raise HTTPException(409, i18n.L("Над этим роликом уже идёт работа", "This video is already being worked on"))
        if issues := COMFY.problems():
            raise HTTPException(400, "; ".join(issues))
        saved = (proj.get("autopilot") or {}).get("req")
        req = Autopilot(**saved) if saved else None

        async def shoot(job: jobs.Job) -> dict:
            if req:
                _final(pid, req.quality)
                await _extend_photo(job, req, pid)
            cur = projects.load(pid)["plan"]
            r = await render.shoot_take(job, pid, i, render._seed(cur, cur["scenes"][i]))
            _state(pid, trial={"scene": i, "file": f"scenes/{r['key']}.mp4"})
            return {**r, "trial": True}
        st = proj["settings"]
        return jobs.submit_task("take", {"project": pid, "scene": i, "trial": True, "name": proj.get("name")}, shoot,
                                estimate=render.estimate(st, [s]) + 20).public()


def _length(req: Autopilot) -> tuple[float, float]:
    """(seconds of the video, seconds of a scene) before the script: a clip's piece of the song (a scene every ~4 s of
    it), a story's length (the model's scene length)."""
    if is_clip(req):
        a = song.analysis(req.song)
        secs = (window(req.song, req.length, req.seconds, req.start)[1] if song.recognised(req.song) or req.length == "own" or (req.length == "whole" and not req.seconds)
                else req.seconds or BEST)
        return min(a.duration, secs), 4.0
    return req.seconds or STORY_SECONDS, float(videomodels.card(req.video_model).grid_seconds)


def _writer(req: Autopilot) -> str:
    """The writer's name for its timings; none found (the route's estimate before any LLM is there): any model's."""
    try:
        return llm.find(req.model).name
    except llm.LLMError:
        return ""


def _spare(req: Autopilot, st: dict) -> tuple[float, bool]:
    """(the share of the shooting to add for the automatic retakes and the face rounds, the figures are rough: too few
    shots or shoots of this model measured on this card) for the settings `st`."""
    c = videomodels.shooter(videomodels.card(st.get("video_model") or req.video_model or videomodels.default()))
    share, n = timings.spare(c.id, shotcheck.retake_budget(st), faces=True)
    return share, n < timings.ENOUGH or timings.samples(videomodels.timing_key(c, st.get("quality") or req.quality)) < timings.ENOUGH


def _estimates(req: Autopilot, proj: Optional[dict]) -> tuple[float, dict]:
    """(total, {stage: seconds}) of the stages still to run: rough before the script (a clip: a scene every ~4 s of
    the song; a story: the model's scene length), this machine's own figures after it (the writer's speed, the
    render's estimate with its cache). The render's part holds the spare for retakes and face rounds (`_spare`)."""
    if what_of(req) == "beat":
        from . import beat_clip
        return beat_clip.estimates(req, proj)
    clip = is_clip(req)
    secs, each = _length(req)
    own = req.script == "own"
    plan = (proj or {}).get("plan") or {}
    n = len(plan.get("scenes") or []) or max(1, round(secs / each))
    from . import frames, places
    # the frames: the scenes that get one once the script is known (a look drawn by every frame - every new scene,
    # looks.needs_frame), before it every scene
    drawn = sum(1 for s in plan["scenes"] if frames.can_draw(plan, s)) if plan.get("scenes") else n
    writer = _writer(req)
    est = {"words": 0 if not clip or song.recognised(req.song) else 40,
           "write": (timings.writer_seconds(writer, n, 10 + 4 * n) if clip else timings.writer_seconds(writer, n, 8 + 3 * n)) + (10 if req.photo else 0),
           "hero": 20 + 15 * TRIES , "places": 25 + places.estimate(4), "frames": frames.estimate(drawn) * 1.4}
    if own:   # the scenes only cut: seconds
        est["write"] = 8 if clip else 2
    ap = standing((proj or {}).get("autopilot"))
    if plan.get("scenes"):
        # until the first shot the request's quality is not in the project yet (_final)
        st = proj["settings"] if ap.get("quality_set") else {**proj["settings"], "quality": req.quality}
        shoot = render.estimate(st, plan["scenes"])
        if ("frames" in (ap.get("done") or []) or proj.get("renders") or ap.get("trial")) and proj.get("id") and all(prompts.is_written(s) for s in plan["scenes"]):   # what is shot already is not shot again
            pre = render.preview(proj, st.get("quality"))
            shoot = min(shoot, pre["seconds"]) if pre["to_shoot"] else 0
    else:
        st = {"aspect": req.aspect, "quality": req.quality, "video_model": req.video_model}
        shoot = render.estimate(st, [{"seconds": secs / n}] * n)
    est["render"] = shoot * (1 + _spare(req, st)[0]) + ASSEMBLY
    done = set(ap.get("done") or [])
    est = {k: round(v) for k, v in est.items() if k in stages_of(req) and k not in done}
    return sum(est.values()), est


# the route «Как снимаем» (the home's seven steps, lib/home.ts STEPS): the server's stages fall on them as on the bar
STEP_OF = {"words": "words", "write": "write", "hero": "hero", "places": "places", "frames": "frames", "render": "shoot"}


@router.post("/api/autopilot/estimate")
def route_estimate(req: Autopilot):
    """The route before the start: the same stages and figures «Сделать ролик» starts its job with (_estimates), by the
    home's steps (the render's assembly, mixing and 1080p are «Монтаж»), what of it is the spare for retakes (`spare`,
    already in `total`) and whether too little is measured to promise (`rough`), the scenes, the
    card the times are of (this PC's GPU, or the cloud server's) and every offered model's time of one scene (the
    «Съёмка» step's model list). Nothing is checked that only the start needs (weights, the engine, the writer)."""
    req = req.model_copy()
    req.what = what_of(req)
    if why := misfit(req.what, bool(req.song), bool(req.photo), req.idea, bool(req.actors)):
        raise HTTPException(400, why)
    if why := beat_misfit(req) or story_misfit(req):
        raise HTTPException(400, why)
    story.check_actors(req, clip=req.what.startswith("clip"))
    if not req.what.startswith("clip") and req.what != "beat":
        req.song = None
    if req.what in ("clip", "story"):
        req.photo = None
    if req.what == "beat":
        from . import beat_clip
        if req.quality not in graphs.QUALITY_MP:
            raise HTTPException(400, i18n.L("Неизвестное качество", "Unknown quality"))
        req.video_model = req.video_model or videomodels.default()
        total, est = _estimates(req, None)
        return {"what": "beat", "total": round(total), "stages": est, "run": list(beat_clip.STAGES), "scenes": 16, "seconds": round(beat_clip.seconds_of(req), 1),
                "model": videomodels.card(req.video_model).name, "gpu": ((sysinfo.vram() or {}).get("name") or "").replace("NVIDIA ", "").replace("GeForce ", "")
                if timings.engine_key() == "local" else timings.engine_key(), "steps": est, "models": {}, "words_done": est.get("words", 0) == 0}
    if req.length not in ("whole", "best", "own") or req.quality not in graphs.QUALITY_MP:
        raise HTTPException(400, i18n.L("Неизвестная длина или качество", "Unknown length or quality"))
    req.video_model = req.video_model or (videomodels.clip_default() if req.song else videomodels.default())
    if not videomodels.offered(req.video_model):
        raise HTTPException(400, i18n.L(f"Неизвестная модель: {req.video_model}", f"Unknown model: {req.video_model}"))
    if req.song:
        try:
            song.public(req.song)
        except EngineError as e:
            raise HTTPException(404, str(e)) from e
    total, est = _estimates(req, None)
    secs, each = _length(req)
    steps: dict[str, int] = {}
    for k, v in est.items():
        steps[STEP_OF[k]] = steps.get(STEP_OF[k], 0) + v
    if "render" in est:   # the assembly is the montage's
        steps["shoot"] = max(0, steps["shoot"] - round(ASSEMBLY))
        steps["montage"] = round(ASSEMBLY)
    st = {"aspect": req.aspect, "quality": req.quality}
    share, rough = _spare(req, st)
    models = {c: round(render.estimate({**st, "video_model": c}, [{"seconds": min(each, videomodels.card(c).max_seconds)}]))
              for c in videomodels.CARDS if videomodels.offered(c)}
    key = timings.engine_key()
    gpu = ((sysinfo.vram() or {}).get("name") or "").replace("NVIDIA ", "").replace("GeForce ", "") if key == "local" else key
    stages = stages_of(req)
    return {"what": req.what, "total": round(total), "stages": est, "steps": steps, "scenes": max(1, round(secs / each)),
            "seconds": round(secs, 1), "run": list(stages), "model": videomodels.card(req.video_model).name, "models": models,
            "gpu": gpu, "spare": round((est["render"] - ASSEMBLY) * share / (1 + share)) if "render" in est else 0, "rough": rough, "words_done": "words" in stages and est.get("words", 0) == 0, "stops": req.stops, "stops_at": stops_at(req)}


class _Lens:
    """The job as one stage sees it: its own start, so the estimate it sets (elapsed + its own rest) lands on the
    job's as the time before the stage + that + the stages after it. Everything else is the job itself."""

    def __init__(self, job: jobs.Job, after: float):
        object.__setattr__(self, "_job", job)
        object.__setattr__(self, "_t0", time.time())
        object.__setattr__(self, "_after", after)

    def __getattr__(self, k):
        return self._t0 if k == "started" else getattr(self._job, k)

    def __setattr__(self, k, v):
        if k == "estimate":
            v = round(self._t0 - (self._job.started or self._t0) + v + self._after)
        setattr(self._job, k, v)


def _state(pid: str, **kw) -> None:
    """project["autopilot"] updated (the project as it is now: the stages save it themselves)."""
    cur = projects.load(pid)
    cur.setdefault("autopilot", {}).update(kw)
    projects.save(cur)


def _promise(times: dict, est: dict, done: list[str], again: set) -> None:
    """What the stages ahead are promised to take, as the page showed it when this run was started; a stage begun keeps
    the figure it was begun with («обещали 1 ч 40 мин — вышло 1 ч 55 мин» after the video); one finished before and run
    `again` has its new part added."""
    for k in again & set(times) & set(est):
        times[k]["promised"] += est[k]
    for k, v in est.items():
        if k not in done and k != "storyboard" and not (times.get(k) or {}).get("actual"):
            times[k] = {"promised": v, "actual": 0}


def _again(pid: str, done: list[str], redo: dict) -> list[str]:
    """«Продолжить» by fact: the stages done whose work became old since (flow.left) are run again for that part only -
    `redo` gets {stage: the places' ids / the scenes' indices} -; a finished video with scenes to shoot is assembled
    again. -> the stages still done."""
    from . import flow
    old = flow.left(projects.load(pid))
    if old["places"] and "places" in done:
        redo["places"] = old["places"]
    if old["frames"]:   # a stage not finished draws only what it has not
        redo["frames"] = old["frames"]
    elif "places" in done and "frames" not in done and old["drawn"]:   # ... and has nothing left
        done = [*done, "frames"]
    again = set(redo)
    if "render" in done and (old["frames"] or old["shoot"] or old["montage"]):
        again.add("render")
    return [x for x in done if x not in again]


async def run(job: jobs.Job, req: Autopilot, pid: Optional[str] = None) -> dict:
    from . import beat_clip
    proj = projects.load(pid) if pid else None
    st = standing((proj or {}).get("autopilot"))
    done: list[str] = list(st.get("done") or [])
    stages = stages_of(req)
    redo: dict[str, list] = {}
    beat, again = req.what == "beat", set()

    def estimates(p: Optional[dict]) -> dict:
        from . import frames, places
        e = _estimates(req, p)[1]
        if "places" in redo and "places" in e:
            e["places"] = round(places.estimate(len(redo["places"])))
        if "frames" in redo and "frames" in e:
            e["frames"] = round(frames.estimate(len(redo["frames"])))
        return e
    if pid and not beat:
        scenes = (proj.get("plan") or {}).get("scenes") or []
        if "write" not in done and scenes and all(prompts.is_written(s) for s in scenes):   # the rest was written on the board
            done += [x for x in ("words", "write") if x in stages and x not in done]
        was = set(done)
        if not st.get("redraw"):   # another look at the storyboard: every frame is drawn in it
            done = _again(pid, done, redo)
        again = was - set(done)
        _state(pid, done=list(done))
        proj = projects.load(pid)
    est = estimates(proj)
    times: dict[str, dict] = copy.deepcopy(st.get("times") or {})
    if not beat:
        _promise(times, est, done, again)
    auto = job.progress["auto"] = {"stages": [{"id": k, "est": est.get(k, 0), "done": k in done} for k in stages], "stage": None,
                                   "what": req.what, "ask": req.ask, "stops": req.stops}
    note = ""
    for stage in stages:
        if stage in done:
            continue
        if pid:   # the estimates of the stages ahead, the script known now
            est = estimates(projects.load(pid))
            for x in auto["stages"]:
                x["est"] = est.get(x["id"], 0) if not x["done"] else x["est"]
        after = sum(est.get(k, 0) for k in stages[stages.index(stage) + 1:] if k not in done)
        auto.update(stage=stage, t=time.time())
        if beat:   # the stages before and between the graph runs leave a finished one's «done» behind: the job is working
            job.progress["stage"] = "running"
        job.estimate = round(time.time() - (job.started or time.time()) + est.get(stage, 0) + after)
        lens = _Lens(job, after)
        if pid:
            _state(pid, stage=stage, error=None, stopped=False, paused=False, finished=False, ask=None, **({} if beat else {"times": times}))
        t0, ended = time.time(), {}

        def spent(t0=t0, stage=stage) -> dict:
            """What the stage took so far, for its `times`; a stage run for the second time adds to it."""
            if beat or stage == "storyboard":
                return {}
            x = times.setdefault(stage, {"promised": est.get(stage, 0), "actual": 0})
            x["actual"] = round(x["actual"] + time.time() - t0)
            return {"times": times}
        try:
            if beat:
                pid = await beat_clip_run(lens, req, pid, stage)
            elif stage == "words":
                note = await _words(lens, req)
            elif stage == "write":
                pid = await (_write(lens, req, pid, note) if is_clip(req) else _write_story(lens, req, pid))
            elif stage == "hero":
                await _hero(lens, req, pid)
            elif stage == "places":
                if why := picture.edit_problem():   # places are only the frames' second picture
                    clip_api.note(pid, "places_error", why)
                elif stage in redo:
                    await clip_api.draw_places(lens, pid, redo[stage])
                else:
                    await clip_api.group_places(lens, pid)
                    await clip_api.draw_places(lens, pid)
            elif stage == "frames":
                await clip_api.draw_frames(lens, pid, only=redo.get(stage))
            elif stage == "storyboard":
                raise Paused()
            elif stage == "render":
                r = await _render(lens, req, pid)
                if not _built(r):   # «Остановить после текущей сцены»: the shots so far stay
                    _state(pid, stopped=True, **spent())
                    return {"project": pid, "complete": False}
                ended = {"failed": r.get("failed") or []}
        except asyncio.CancelledError:
            if pid:
                _state(pid, stopped=True, **spent())
            raise
        except beat_clip.Stopped:   # «Остановить после текущей сцены» in a beat clip: the work so far stays
            if pid:
                _state(pid, stopped=True)
            return {"project": pid, "complete": False}
        except Paused as p:
            if stage == "storyboard":
                _final(pid, req.quality)
            return _pause(job, pid, stage, ask=p.ask, **spent())
        except Exception as e:  # noqa: BLE001 - the stage named, «Продолжить» goes on from it
            msg = getattr(e, "detail", None) or str(e) or type(e).__name__
            if pid:
                _state(pid, error=msg, **spent())
            raise EngineError(i18n.L(f"Этап «{name(stage)}»: {msg}", f"Stage «{name(stage)}»: {msg}")) from e
        done.append(stage)
        next(x for x in auto["stages"] if x["id"] == stage)["done"] = True
        if pid:
            _state(pid, done=list(done), **({"redraw": False} if stage == "frames" else {}), **spent())
        if (nxt := pause_before(req, stages, stage, done)) and pid and stage not in redo and not (stage == "hero" and _picked(pid)):
            # «на каждом шаге»: the step is done, the project waits for the user's «Дальше»
            if nxt == "storyboard":
                _final(pid, req.quality)
            return _pause(job, pid, nxt)
    auto["stage"] = None
    _state(pid, stage=None, finished=True, **ended)
    return {"project": pid, "complete": not ended.get("failed"), **ended}


def _pause(job, pid: str, stage: str, ask: Optional[dict] = None, **kw) -> dict:
    """The project waits for the user before `stage` (or in it, with the question `ask`): the job ends «done» - what was
    asked of it is done - but it is not a finished video."""
    job.progress["auto"]["stage"] = None
    job.progress["stage"] = "paused"
    _state(pid, stage=stage, stopped=True, paused=True, ask=ask, **kw)
    return {"project": pid, "complete": False, "paused": stage}


def _picked(pid: str) -> bool:
    """The only hero was just picked by the user: the step's stop has been, no second one right after it."""
    p = projects.load(pid)
    return bool((p.get("autopilot") or {}).get("hero_ok")) and len((p.get("plan") or {}).get("cast") or []) <= 1


async def beat_clip_run(job, req: Autopilot, pid: Optional[str], stage: str) -> Optional[str]:
    from . import beat_clip
    return await beat_clip.run_stage(job, req, pid, stage)


async def _words(job, req: Autopilot) -> str:
    """The words with their times (Demucs + Whisper), unless known: the singing scenes and the best minute need them. A
    failure is noted, not fatal - the clip is written without singing scenes, as «Клип из песни» does."""
    if song.recognised(req.song):
        return ""
    try:
        await clip_api._recognise(job, req.song)
    except EngineError as e:
        return str(e)
    return ""


async def _write(job, req: Autopilot, pid: Optional[str], note: str) -> str:
    """The clip's project (made now, or the one whose writer failed) and its script: the scenes cut on the song, the
    treatment, the hero (described from the photo), every scene written. -> the project's id."""
    start, seconds = window(req.song, req.length, req.seconds, req.start)
    try:
        pid, write, _, _ = clip_api.start_clip(_clip_req(req, start, seconds), pid)
    except HTTPException as e:
        raise EngineError(str(e.detail)) from e
    job.params["project"] = pid
    _state(pid, req=req.model_dump(), window=[start, seconds], done=["words"], stage="write", started=time.time())
    await write(job)
    cur = projects.load(pid)
    if req.script == "own":   # the skeleton, saved by the clip's own run: the user writes on the board («Написать остальные»)
        if not (cur.get("plan") or {}).get("scenes"):
            raise EngineError(i18n.L("Не удалось нарезать сцены", "The scenes could not be cut"))
        return pid
    if not (cur.get("plan") or {}).get("scenes"):
        raise EngineError(i18n.L("Сценарист не написал сцены", "The writer wrote no scenes"))
    if note:
        cur["plan"].setdefault("clip", {})["lyrics_error"] = note
    sing_cameras(cur["plan"])
    cur["plan"] = check.plan(cur["plan"])
    projects.save(cur)
    return pid


def sing_cameras(plan: dict) -> None:
    """The singers push in (a close-up) or orbit (medium) instead of formula 3's handheld: LTX 2.3 lost the face from
    its frame in 13 of 29 handheld singing scenes (2026-11-02), «Ночной дрифт» with these cameras held it. «Вид» may
    have its own camera for singers (a drawn or animated look: a slow push-in). The graph's «Сценарист клипа» too."""
    cam = looks.camera_for_singing(plan)
    for s in plan["scenes"]:
        if s.get("shot") == "sing" and s.get("camera") in (None, "static", "handheld"):
            s["camera"] = cam or ("push_in" if prompts.base_framing(s.get("framing")) == "close" and s.get("framing") else "orbit")


async def _write_story(job, req: Autopilot, pid: Optional[str]) -> str:
    """A story's project (made now, as «Расписать сцены» makes it, or the one whose writer failed) and its storyboard
    written from the idea (story.py). -> the project's id."""
    nr = _story_req(req)
    model = llm.find(req.model)
    if req.script == "own":   # «пишу сам»: the empty storyboard of the length, as «Свои промты» makes it
        if pid is None:
            from . import main   # late: main imports this module
            nr.manual = True
            if not nr.photo_start:   # only «Первый кадр» has a place in an empty storyboard (story_misfit refuses a hero photo)
                nr.photo = None
            pid = main._manual_project(nr)["project"]
            job.params["project"] = pid
            _state(pid, req=req.model_dump(), done=[], stage="write", started=time.time())
        return pid
    if pid is None:
        proj = story.create(nr, model)
        pid = proj["id"]
        proj["name"] = nr.idea.strip()[:60]
        projects.save(proj)
        job.params["project"] = pid
        _state(pid, req=req.model_dump(), done=[], stage="write", started=time.time())
    cur = projects.load(pid)
    if not (cur.get("plan") or {}).get("scenes"):
        job.progress["stage"] = "writing"
        await story.write(pid, story.plan_for(nr, model, cur["settings"].get("photo"), projects.folder(pid)), nr.mode)
    if not (projects.load(pid).get("plan") or {}).get("scenes"):
        raise EngineError(i18n.L("Сценарист не написал сцены", "The writer wrote no scenes"))
    return pid


def _try_view(t: dict) -> dict:
    return {"file": t["file"], "faces": t.get("faces"), "sim": t.get("sim")}


async def _hero(job, req: Autopilot, pid: str) -> None:
    """The hero's portrait, approved as the casting tab would: from the user's photo FLUX.2 Klein draws TRIES tries and
    the likest (SFace, one face, at least FRAME_FACE_MIN) is approved - none that close: the photo itself stays; without a
    photo Krea 2 draws tries until one has a single face, and that one is approved; none has - the first cut to its
    biggest face (hero.one_face), as it is only when even that fails. «Спрашивать меня»: every try is drawn and the
    user picks («Выберите героя»: the job ends with the question, Paused; _go_on takes the answer), or asks for others. A
    story's other heroes get a portrait each the same way, without asking."""
    from . import hero
    proj = projects.load(pid)
    cast = (proj["plan"].get("cast") or [])
    if proj["plan"].get("mode") == "none" or not cast or all(c.get("from_actor") for c in cast):
        return   # nobody, or library actors only: their pictures are approved already
    # with an actor as hero 1 the project's photo (if any) is scene 1's start picture, not the hero's
    photo = bool(proj["settings"].get("photo")) and not cast[0].get("from_actor")
    if photo:
        if why := picture.edit_problem():   # the photo itself stays the hero
            clip_api.note(pid, "draw_error", why)
            return
        if not cast[0].get("en"):
            return
    elif why := picture.problem():
        raise EngineError(why)
    ok = (proj.get("autopilot") or {}).get("hero_ok")   # the user picked, or took the marked one
    if not ok and not cast[0].get("from_actor") and not (cast[0].get("photo") and not photo):   # «Продолжить» after the portrait was approved: it stays
        new = await _tries(job, pid, 0, photo, every=req.ask)
        best = _best(pid, new, photo, crop=not req.ask)
        if req.ask:
            raise Paused({"kind": "hero", "id": uuid.uuid4().hex[:8], "photo": photo, "tries": [_try_view(t) for t in new],
                          "best": best["file"] if best else None, "was": cast[0].get("photo")})
        if best:
            cur = projects.load(pid)
            hero.pick(cur, 0, best["file"])
            cur["plan"] = check.plan(cur["plan"])
            projects.save(cur)
    if is_clip(req):
        return
    for i in range(1, len(projects.load(pid)["plan"].get("cast") or [])):
        c = projects.load(pid)["plan"]["cast"][i]
        if c.get("photo") or not (c.get("en") or "").strip():
            continue
        if why := picture.problem():   # hero 1 came from the photo (the other model): the rest stay without a portrait
            clip_api.note(pid, "draw_error", why)
            return
        best = _best(pid, await _tries(job, pid, i, False, every=False), False, i)
        if best:
            cur = projects.load(pid)
            hero.pick(cur, i, best["file"])
            cur["plan"] = check.plan(cur["plan"])
            projects.save(cur)


async def _tries(job, pid: str, i: int, photo: bool, every: bool) -> list[dict]:
    """New tries of hero i: from the photo (FLUX.2 Klein, TRIES of them), else Krea 2 until one has a single face
    (`every`: all TRIES, for the user to choose)."""
    from . import hero
    before = {t["file"] for t in projects.load(pid)["plan"]["cast"][i].get("tries") or []}
    if photo:
        proj = await hero.photo_tries(job, pid, i, TRIES)
        return [t for t in proj["plan"]["cast"][i].get("tries") or [] if t["file"] not in before]
    new = []
    for _ in range(TRIES):
        proj = await hero.tries(job, pid, i, 1)
        new.append(proj["plan"]["cast"][i]["tries"][-1])
        if new[-1].get("faces") == 1 and not every:
            break
    return new


def _best(pid: str, new: list[dict], photo: bool, i: int = 0, crop: bool = True) -> Optional[dict]:
    """The try the autopilot takes: from a photo the likest with one face that is close enough (none: None, the photo
    stays); else the first with one face, else the first cut to its biggest face, else the first. `crop` off: the first
    try itself instead of a cut (a new file the user was not offered)."""
    from . import hero
    if not new:
        return None
    if photo:
        good = [t for t in new if t.get("faces") == 1 and (t.get("sim") or 0) >= config.FRAME_FACE_MIN]
        return max(good, key=lambda t: t["sim"]) if good else None
    one = next((t for t in new if t.get("faces") == 1), None)
    if one or not crop:
        return one or new[0]   # `crop` off: the answer must be one of the tries offered (the cut is made after it)
    return next((c for t in new if (c := hero.one_face(pid, i, t["file"]))), new[0])


def trial_scene(plan: dict) -> Optional[int]:
    """The scene «Пробная сцена» shoots: a new written scene (a continuation needs its source shot first) - the first
    singing one, else the first with the hero, else the first."""
    new = [s for s in plan.get("scenes") or [] if s.get("kind") != "continue" and prompts.is_written(s)]
    people = plan.get("mode") != "none"
    for cond in (lambda s: s.get("shot") == "sing", lambda s: people and not prompts.no_cast(plan, s), lambda s: True):
        if x := next((s for s in new if cond(s)), None):
            return x["index"]
    return None


def _final(pid: str, quality: str) -> dict:
    """The quality asked (the final by default) with 1080p out, saved before anything is shot - once in a project's life:
    a quality or a size changed at the storyboard's stop, or after the video, is the user's."""
    cur = projects.load(pid)
    if (cur.get("autopilot") or {}).get("quality_set"):
        return cur
    st = cur["settings"]
    if cur.get("autopilot"):
        cur["autopilot"]["quality_set"] = True
    st["quality"] = quality
    st["output"] = {**(st.get("output") or {}), "size": "1080p"}
    return projects.save(cur)


async def _extend_photo(job, req: Autopilot, pid: str) -> None:
    """«Оживить фото»: before scene 1 is shot, the user's photo of another shape than the video is extended to it
    (photo_extend: Klein paints the missing sides, the photo stays as it is in the middle) instead of cropped to a close-up
    (2026-12-10). Done once (the scene then starts from the new file); a failure is noted and the photo is cropped as before."""
    if what_of(req) != "story_start":
        return
    try:
        await photo_extend.extend(job, pid, 0)
    except Exception as e:  # noqa: BLE001 - an extension is a bonus, never a blocker (a cancel still goes through)
        clip_api.note(pid, "extend_error", getattr(e, "detail", None) or str(e) or type(e).__name__)


async def _render(job, req: Autopilot, pid: str) -> dict:
    """The quality asked (the final by default) with 1080p out, then the project's own render: every scene shot with its
    checks and retakes (lips, black or frozen shots), the montage, the song, the RTX upscale."""
    if issues := COMFY.problems():
        raise EngineError("; ".join(issues))
    _final(pid, req.quality)
    await _extend_photo(job, req, pid)
    cur = projects.load(pid)
    pre = render.preview(cur)
    job.estimate = pre["seconds"] + pre.get("spare", 0) + 60
    r = await render.run(job, pid)
    return await _faces(job, pid, r) if _built(r) and not job.stop_after else r


def _built(r: dict) -> bool:
    """The video is there: whole, or without the scenes that could not be shot (render.run)."""
    return bool(r.get("complete") or (r.get("failed") and r.get("video")))


def _scores(pid: str) -> dict[str, tuple[int, Optional[float]]]:
    """{scene id: (its seed, how like the hero's portrait its face is)} of the shot scenes with the hero framed close
    or medium - the median over five frames (checks.hero_similarity, the render's own `hero` check); None: no single
    face to judge."""
    from . import checks, hero
    proj = projects.load(pid)
    plan, folder = proj["plan"], projects.folder(pid)
    portrait = hero.face_path(proj, 0) if plan.get("cast") else None   # a library actor's face panel when there is one
    r = (proj.get("renders") or {}).get(proj["settings"].get("quality") or "draft") or {}
    if not portrait:
        return {}
    by_id = {s.get("id"): s for s in plan["scenes"]}
    out = {}
    for sh in r.get("shots") or []:
        s = by_id.get(sh.get("id"))
        if s and face_judged(plan, s) and (folder / sh["file"]).exists():
            out[s["id"]] = (sh["seed"], checks.hero_similarity(folder / sh["file"], portrait))
    return out


def face_judged(plan: dict, s: dict) -> bool:
    """A scene the face audit judges: the hero in it, framed close or medium (checks.HERO_MIN). The graph's
    «Развернуть в сцены» marks such scenes (`cut.face`) for its montage's «Проверять лица»."""
    from . import checks
    return not prompts.no_cast(plan, s) and prompts.faces_apply(plan) and s.get("framing") in checks.HERO_MIN


async def face_rounds(job, scores, reshoot) -> Optional[dict[str, int]]:
    """The face audit's rounds, the button's and the graph's: `scores()` -> {scene: (its seed, how like the hero its
    face is | None)} of the shots as they are; a scene below FRAME_FACE_MIN (and no take of it that close yet) is shot
    again with another seed by `reshoot(bad ids)` (-> False: stopped), up to FACE_ROUNDS rounds. -> {scene: the seed
    of its likest take} to keep, None when stopped."""
    best: dict[str, tuple[float, int]] = {}
    for rnd in range(FACE_ROUNDS + 1):
        sc = await scores()
        for k, (seed, v) in sc.items():
            if v is not None and (k not in best or v > best[k][0]):
                best[k] = (v, seed)
        bad = [k for k, (_, v) in sc.items() if v is not None and v < config.FRAME_FACE_MIN and best[k][0] < config.FRAME_FACE_MIN]
        job.progress["faces"] = {"round": rnd, "bad": len(bad), "judged": len(sc)}
        if not bad or rnd == FACE_ROUNDS:
            break
        if not await reshoot(bad):
            return None
    return {k: seed for k, (_, seed) in best.items()}


async def _faces(job, pid: str, r: dict) -> dict:
    """The face audit after the shooting: a scene whose face is not the hero's (below FRAME_FACE_MIN) is shot again
    with another seed, up to FACE_ROUNDS rounds (face_rounds); every scene keeps its likest take (the others stay its
    takes), and the video is assembled from them (the cache: nothing shot twice). A scene that could not be shot is not
    tried again here; a round that fails leaves the video that is there. The rounds' time goes to timings.record_shoot."""
    last, first, t0 = {"r": r}, r.get("spent") or {}, time.time()
    skip = {x["id"]: x["why"] for x in r.get("failed") or []}

    async def scores():
        return await asyncio.to_thread(_scores, pid)

    async def reshoot(bad: list[str]) -> bool:
        cur, seeds = projects.load(pid), {}
        for s in cur["plan"]["scenes"]:
            if s.get("id") in bad:
                seeds[s["id"]] = s.get("seed")
                old = render.takes_of(cur["plan"], s)   # the shot before stays a take, as «Новый дубль» does
                s["seed"] = random.randrange(1, 2**31)
                s["takes"] = old + [s["seed"]]
        projects.save(cur)
        try:
            r2 = await render.run(job, pid, skip)
        except Interrupted:
            raise
        except Exception as e:  # noqa: BLE001 - the video is there: it stays, and says why its faces were not judged to the end
            if asyncio.current_task().cancelling():
                raise
            cur = projects.load(pid)
            for s in cur["plan"]["scenes"]:
                if s.get("id") in seeds:
                    s["seed"] = seeds[s["id"]]
            projects.save(cur)
            clip_api.note(pid, "faces_error", getattr(e, "detail", None) or str(e) or type(e).__name__)
            return False
        last["r"] = r2
        return _built(r2)

    keep = await face_rounds(job, scores, reshoot)
    if first.get("scenes"):
        cur = projects.load(pid)
        timings.record_shoot(videomodels.shooter(videomodels.of(cur["settings"])).id, first["scenes"], first["base"], faces=time.time() - t0)
    if keep is None:
        return last["r"]
    cur, changed = projects.load(pid), False
    for s in cur["plan"]["scenes"]:
        if s.get("id") in keep and s.get("seed") != keep[s["id"]]:
            s["seed"] = keep[s["id"]]
            changed = True
    r = last["r"]
    if changed:
        projects.save(cur)
        r = await render.run(job, pid, skip)
    return r
