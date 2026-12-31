"""Library actors as the heroes of the home's video (POST /api/autopilot, /api/autopilot/estimate, /api/projects,
/api/clips with `actors`) without a GPU or an LLM: the checks and their messages, what the box makes of it
(understand), the cast seeded from the library (texts, kind, the pictures copied in, `actor` for usage()), the writer
told the cast is fixed (by number and name) and keeping it, «@Имя» made plain, no hero stage and no hero estimate,
a clip with its singer from the library, and the same requests without actors as before.

    .venv\\Scripts\\python.exe tools\\test_home_actors.py
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import shutil
import sys
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, autopilot as ap, clip_api, config, frames, hero, jobs, library, looks, picture, projects, render, song, story  # noqa: E402
from app.llm import client as llm, writer  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


class Patch:
    """Stand-ins put on modules for one test, taken off after it."""

    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)
        self.saved.clear()


tmp = Path(tempfile.mkdtemp(prefix="test_home_actors_"))
config.DATA_DIR = tmp   # the library, the projects, the songs and the photos go into a temp folder
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
song.SONGS = tmp / "songs"
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()

MODEL = SimpleNamespace(id="stand-in.gguf", name="stand-in", mmproj="mm.gguf")
BLIND = SimpleNamespace(id="blind.gguf", name="blind", mmproj=None)
cl = AsgiClient(main.app)


def png(path: Path, size=(320, 480), color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def make_actor(fields: dict, pics=("photo", "ref", "face")) -> str:
    a = actors.save(fields)
    for k, w in enumerate(pics):
        actors.put_image(a["id"], w, png(tmp / "src" / f"{a['id']}_{w}.png", (512, 512) if w == "face" else (320, 480), (40 * k, 90, 120)))
    return a["id"]


MASHA = make_actor({"name": "Маша", "look_en": "a 24-year-old woman with long dark wavy hair and brown eyes", "look_ru": "девушка с длинными тёмными волосами",
                    "outfit_en": "a cream silk blouse and blue jeans", "outfit_ru": "кремовая блузка и джинсы", "kind": "person"})
PETYA = make_actor({"name": "Петя", "look_en": "a man in his 40s with a short grey beard and blue eyes", "look_ru": "мужчина с седой бородой",
                    "outfit_en": "a navy wool coat", "kind": "person"}, pics=("photo",))
REX = make_actor({"name": "Рекс", "look_en": "a large ginger dog with floppy ears", "kind": "animal"}, pics=("photo", "face"))
NOPIC = make_actor({"name": "Без фото", "look_en": "a tall woman"}, pics=())
MUTE = make_actor({"name": "Немой", "kind": "person"}, pics=("photo",))           # no look text at all: the picture is described
RUONLY = make_actor({"name": "Оля", "look_ru": "девушка с короткой стрижкой"}, pics=("photo",))
png(config.COMFY_INPUT / "start.png")

SID = "5e5e00000002"   # a made-up song (tools/test_graph_song.py's): 100 BPM, 40 s, words in the loud middle
BPM, DOWN, DUR = 100.0, 0.3, 40.0
BEAT = 60 / BPM


def make_song() -> None:
    d = song.SONGS / SID
    shutil.rmtree(d, ignore_errors=True)
    (d / "lyrics").mkdir(parents=True)
    with wave.open(str(d / "song.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\0\0" * int(8000 * DUR))
    beats = [round(DOWN + k * BEAT, 4) for k in range(int((DUR - DOWN) / BEAT) + 1)]
    bars = beats[::4]
    energy = [0.3 if t < 10 or t > 30 else 0.9 for t in bars]

    def sec(kind, b0, b1, e):
        return {"kind": kind, "start": bars[b0], "end": bars[b1] if b1 < len(bars) else DUR, "bar0": b0, "bar1": b1, "energy": e}
    a = {"duration": DUR, "bpm": BPM, "beat_s": BEAT, "bar_s": 4 * BEAT, "downbeat": DOWN, "beats": beats, "bars": bars,
         "bar_energy": energy, "bar_rms": energy, "sections": [sec("intro", 0, 4, 0.3), sec("drop", 4, 12, 0.9), sec("outro", 12, len(bars), 0.3)]}
    (d / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"name": "Тестовая песня.wav"}, ensure_ascii=False), encoding="utf-8")
    lines = [{"start": 10.5 + 4 * k, "end": 13.5 + 4 * k, "text": t} for k, t in enumerate(["la la love", "dance all night", "la la love", "dance all night"])]
    (d / "lyrics" / "lyrics.json").write_text(json.dumps({"lines": lines, "language": "en", "words": []}), encoding="utf-8")


make_song()


class FakeLlm:
    """The writer's model: every answer made from the schema it is asked for; what it was asked is kept."""

    def __init__(self, seen: list):
        self.model = SimpleNamespace(name="fake")
        self.calls, self.cached, self.seen = 0, 0, seen

    async def chat_json(self, system, user, schema, **kw):
        self.calls += 1
        self.seen.append({"user": user, "schema": schema, "images": kw.get("images")})
        props = schema.get("properties") or {}
        if "people" in props:   # rewrite_looks
            return {"people": [{"en": "a young woman with a short pixie haircut and green eyes", "outfit_en": "a red raincoat"}] * props["people"]["minItems"]}
        if "gender" in props:   # describe_with
            return {"gender": "male", "age": 33, "en": "a 33-year-old man with curly black hair and a thin moustache, " + "tall " * 10,
                    "outfit_en": "a denim jacket", "ru": "мужчина с кудрявыми чёрными волосами и тонкими усами, высокий, худой", "outfit_ru": "джинсовка"}
        out = {"title_ru": "История", "style_en": "live-action cinematic film, natural light, soft contrast, warm palette, shallow depth of field, gentle haze.",
               "audio_en": "city ambience"}
        if "cast" in props:
            out["cast"] = [{"gender": "female", "age": 30, "en": "an invented person " * 10, "outfit_en": "x", "ru": "x", "outfit_ru": "x", "kind": "person"}] * props["cast"]["minItems"]
        if "scenes" in props:
            out["scenes"] = [{"ru": "Маша идёт по улице.", "beats_en": ["She walks slowly toward the camera along the street."], "framing": "medium",
                              "camera": "static", "sound_en": "", "place_en": "A quiet street at dusk.", "to_en": "", "who": [1, 2]}
                             for _ in range(props["scenes"]["minItems"])]
        return out


def fake_session(seen: list):
    @contextlib.asynccontextmanager
    async def session(model_id=None):
        yield FakeLlm(seen)
    return session


def status(r) -> tuple[int, str]:
    d = r.json() if r.status_code != 200 else {}
    return r.status_code, str(d.get("detail") or "")


def common(pt: Patch, model=MODEL) -> None:
    pt(llm, "find", lambda mid=None: model)
    pt(llm, "session", fake_session([]))   # never a real model server here (a test that reads the prompts puts its own)
    pt(ap.COMFY, "problems", lambda: [])
    pt(ap.videomodels, "weights_missing", lambda c: [])


def run_job(job_public: dict):
    """A queued job's coroutine run here (no queue worker in a test)."""
    jid = job_public["id"]
    job = jobs.JOBS[jid]
    job.status, job.started = "running", __import__("time").time()
    fn = jobs._tasks.pop(jid)
    try:
        return asyncio.run(fn(job))
    finally:
        jobs.JOBS.pop(jid, None)


# ---------------------------------------------------------------------------------------------------------------
def understand() -> None:
    print("«Поняли так» with actors")
    u = ap.understand
    ok(u(False, False, "", True) == "story_hero" and u(False, False, "идея", True) == "story_hero", "actors -> the heroes of a story")
    ok(u(False, True, "", True) == "story_start", "actors + a photo -> the photo starts the story")
    ok(u(True, False, "", True) == "clip_hero" and u(True, True, "", True) == "clip_hero", "a song + actors -> a clip with this hero")
    for song_ in (False, True):   # without actors: as before
        for photo in (False, True):
            for text in ("", "история"):
                ok(u(song_, photo, text) == u(song_, photo, text, False), f"no actors, as before: song={song_} photo={photo} text={text!r}")
    m = ap.misfit
    ok(m("story_hero", False, False, "", True) is None and m("clip_hero", True, False, "", True) is None, "actors are a hero: no photo needed")
    ok(m("story_start", False, False, "", True) is not None, "«первый кадр» still needs a photo")
    ok(m("story_hero", False, True, "", True) is not None and m("clip_hero", True, True, "", True) is not None, "actors + a hero photo: refused")
    ok(m("story_start", False, True, "", True) is None, "actors + a start photo: fine")
    w = ap.what_of
    ok(w(ap.Autopilot(what="story", idea="Танцует лезгинку", actors=["actor-x"])) == "story_hero"
       and w(ap.Autopilot(what="clip", song="s", actors=["actor-x"])) == "clip_hero",
       "a remembered «История»/«Клип» with actors picked becomes the hero kind (the actors are not dropped)")
    ok(w(ap.Autopilot(what="story", idea="Танцует лезгинку")) == "story" and w(ap.Autopilot(what="story_start", photo="p", actors=["a"])) == "story_start",
       "no actors, or a kind with heroes: as given")


def validation() -> None:
    print("the checks (400 with the reason)")
    pt = Patch()
    common(pt)
    try:
        base = {"idea": "Маша гуляет по городу", "video_model": "h3", "seconds": 10}
        for path in ("/api/autopilot/estimate", "/api/autopilot"):
            c, d = status(cl.post(path, {**base, "actors": ["actor-00000000"]}))
            ok(c == 400 and "актёра" in d.lower() or "actor" in d.lower(), f"{path}: an unknown actor: {c} ({d})")
            c, d = status(cl.post(path, {**base, "actors": [MASHA, PETYA, REX, MUTE]}))
            ok(c == 400 and ("3" in d), f"{path}: more than 3: {c} ({d})")
            c, d = status(cl.post(path, {**base, "actors": [NOPIC]}))
            ok(c == 400 and "Без фото" in d, f"{path}: an actor with no picture: {c} ({d})")
            c, d = status(cl.post(path, {**base, "actors": [MASHA, MASHA]}))
            ok(c == 400, f"{path}: one actor twice: {c} ({d})")
            c, d = status(cl.post(path, {"song": SID, "actors": [MASHA, PETYA], "video_model": "ltx23"}))
            ok(c == 400 and ("клип" in d.lower() or "clip" in d.lower()), f"{path}: a clip with two actors: {c} ({d})")
            c, d = status(cl.post(path, {**base, "what": "story_hero", "photo": "start.png", "actors": [MASHA]}))
            ok(c == 400 and ("первым кадром" in d or "first frame" in d), f"{path}: actors + a hero photo: {c} ({d})")
            c, d = status(cl.post(path, {"song": SID, "photo": "start.png", "actors": [MASHA], "video_model": "ltx23"}))
            ok(c == 400 and ("вместе" in d or "together" in d), f"{path}: a clip with an actor and a photo: {c} ({d})")
        # «История» remembered with actors picked: the actors play (a story with heroes), so they are checked
        # (2026-12-10: they used to be left out silently, and the studio drew a hero of its own)
        c, _ = status(cl.post("/api/autopilot/estimate", {**base, "what": "story", "actors": ["actor-00000000"]}))
        ok(c == 400, "«История» with an actor: the actor plays, an unknown one is refused")
        c, _ = status(cl.post("/api/autopilot/estimate", {**base, "what": "story", "actors": [MASHA]}))
        ok(c == 200, "«История» with a known actor: accepted as a story with heroes")
        # POST /api/projects and /api/clips: the same checks
        c, d = status(cl.post("/api/projects", {**base, "actors": ["actor-00000000"]}))
        ok(c == 400 and "actor-00000000" in d, f"/api/projects: an unknown actor: {c}")
        c, d = status(cl.post("/api/clips", {"song": SID, "actors": [MASHA, PETYA]}))
        ok(c == 400 and ("клип" in d.lower() or "clip" in d.lower()), f"/api/clips: two actors: {c} ({d})")
        c, d = status(cl.post("/api/clips", {"song": SID, "actors": [MASHA], "photo": "start.png"}))
        ok(c == 400 and ("вместе" in d or "together" in d), f"/api/clips: an actor and a photo: {c} ({d})")
        # no vision model: fine with look texts, refused when an actor has none
        pt(llm, "find", lambda mid=None: BLIND)
        ok(cl.post("/api/autopilot", {**base, "actors": [MASHA]}).status_code == 200, "a writer that can't see: fine, actors need no eyes")
        jobs.JOBS.clear()
        jobs._tasks.clear()
        c, d = status(cl.post("/api/autopilot", {**base, "actors": [MUTE]}))
        ok(c == 400 and "Немой" in d, f"... but an actor with no look text needs them: {c} ({d})")
        c, d = status(cl.post("/api/clips", {"song": SID, "actors": [MUTE]}))
        ok(c == 400 and "Немой" in d, f"... in a clip too: {c}")
    finally:
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def unit() -> None:
    print("an actor as a cast member")
    d = tmp / "unit"
    c = actors.cast_member(MASHA, d)
    ok((c["name"], c["en"], c["outfit_en"], c["ru"], c["outfit_ru"], c["kind"], c["actor"], c["from_actor"]) ==
       ("Маша", "a 24-year-old woman with long dark wavy hair and brown eyes", "a cream silk blouse and blue jeans",
        "девушка с длинными тёмными волосами", "кремовая блузка и джинсы", "person", MASHA, True), "the library's texts, kind, id")
    ok((c["gender"], c["age"]) == ("female", 24), f"gender and age from the look ({c['gender']}, {c['age']})")
    ok(c["photo"] == f"{MASHA}.png" and c["face"] == f"{MASHA}_face.png" and (d / c["photo"]).exists() and (d / c["face"]).exists(), "photo + face copied in")
    ok((d / c["photo"]).read_bytes() == actors.image_path(MASHA, "ref").read_bytes(), "the photo is the look reference (full length)")
    p = actors.cast_member(PETYA, d)
    ok((p["gender"], p["age"]) == ("male", 45) and "face" not in p and (d / p["photo"]).read_bytes() == actors.image_path(PETYA, "photo").read_bytes(),
       "no ref: the photo; no face panel: no `face`; «in his 40s» -> 45")
    r = actors.cast_member(REX, d)
    ok(r["kind"] == "animal" and (r["gender"], r["age"]) == ("other", 0) and r.get("face"), "an animal: kind kept, no gender or age")
    ok(actors.cast_member(RUONLY, d).get("ru_dirty") and not actors.cast_member(MUTE, d).get("ru_dirty"), "Russian only: to be put into English")
    ok(actors.unmention("@Маша и @Петя у моря, @Кто-то", ["Маша", "Петя"]) == "Маша и Петя у моря, @Кто-то", "«@Имя» of a chosen actor: plain")
    ok(actors.unmention("@Маша Н. и @Маша", ["Маша", "Маша Н."]) == "Маша Н. и Маша", "... the longest name first")
    proj = {"plan": {"cast": [c]}, "settings": {}}
    ok({c["photo"], c["face"]} <= projects.used_files(proj), "used_files keeps the photo and the face")

    print("the writer keeps a cast given from the library")
    for fx in ("one", "several"):
        pl = writer.new_plan("x", 10, fx, seed=1)
        pl["cast"] = [dict(c)] if fx == "one" else [dict(c), dict(p)]
        before = json.loads(json.dumps(pl["cast"]))
        from app.planner import prompts
        prompts.fix_cast(pl)
        looks.choose_request(pl, "cinema", "live_cinema", "")
        looks.apply(pl)
        ok([(x["en"], x["outfit_en"]) for x in pl["cast"]] == [(x["en"], x["outfit_en"]) for x in before], f"{fx}: fix_cast and the look's rules leave the words")
        ok(writer.fixed_cast(pl) is pl["cast"] and not prompts.cast_problems(pl), f"{fx}: fixed, no cast problems")
    t = writer.fixed_text([c, p])
    ok("exactly 2 characters" in t and "Character 1 (called «Маша» in the idea): a 24-year-old woman" in t and "Character 2 (called «Петя»" in t, "the writer's lines: who is who")
    seen: list = []
    pt = Patch()
    pt(writer.client, "session", fake_session(seen))
    try:
        pl = writer.new_plan("x", 10, "one", seed=1)
        pl["cast"] = [actors.cast_member(MUTE, d)]
        asyncio.run(writer._given_looks(FakeLlm(seen), pl, d))
        ok("curly black hair" in pl["cast"][0]["en"] and seen[-1]["images"] and pl["cast"][0]["name"] == "Немой" and pl["cast"][0]["actor"] == MUTE,
           "no look text: the picture described, the name and id kept")
        pl["cast"] = [actors.cast_member(RUONLY, d)]
        asyncio.run(writer._given_looks(FakeLlm(seen), pl, d))
        ok("pixie" in pl["cast"][0]["en"] and not pl["cast"][0].get("ru_dirty") and pl["cast"][0]["ru"] == "девушка с короткой стрижкой", "Russian only: put into English, the Russian kept")
    finally:
        pt.undo()
    shutil.rmtree(d, ignore_errors=True)


def story_one() -> None:
    print("one actor: a story")
    pt = Patch()
    common(pt)
    seen: list = []
    calls: list = []
    pt(writer.client, "session", fake_session(seen))
    pt(writer, "_fix_round", lambda *a, **k: asyncio.sleep(0))

    def stage(nm):
        async def f(job, *a, **k):
            calls.append(nm)
            return {"complete": True} if nm == "render" else None
        return f
    pt(ap, "_render", stage("render"))
    pt(clip_api, "group_places", stage("places"))
    pt(clip_api, "draw_places", stage("places_draw"))
    pt(clip_api, "draw_frames", stage("frames"))
    pt(picture, "edit_problem", lambda: None)

    async def no_tries(*a, **k):
        calls.append("TRIES")
        raise AssertionError("no tries for an actor")
    pt(hero, "tries", no_tries)
    pt(hero, "photo_tries", no_tries)
    pid = None
    try:
        req = ap.Autopilot(idea="@Маша находит старое письмо на чердаке", video_model="h3", seconds=10, actors=[MASHA], ask=False,
                           delivery="cinema", look="live_cinema", mode="several")
        ok(ap.what_of(req) == "story_hero" and "hero" not in ap.stages_of(req), f"story_hero, no hero stage: {ap.stages_of(req)}")
        ap._check(req)
        ok(req.idea == "Маша находит старое письмо на чердаке", "«@Маша» made plain before the writer")
        ok(ap._story_req(req).mode == "one" and ap._story_req(req).actors == [MASHA], "one actor: mode «one» (the request's own mode ignored)")
        job = jobs.Job(id="tactor1", params={"project": None}, kind="autopilot", status="running", steps=0)
        job.started = __import__("time").time()
        r = asyncio.run(ap.run(job, req))
        pid = job.params["project"]
        cur = projects.load(pid)
        cast = cur["plan"]["cast"]
        ok(r["complete"] and "TRIES" not in calls and "hero" not in calls, f"done, no tries, no hero stage ({calls})")
        ok(len(cast) == 1 and cast[0]["actor"] == MASHA and cast[0]["from_actor"] and cast[0]["name"] == "Маша"
           and cast[0]["en"] == actors.get(MASHA)["look_en"] and cast[0]["outfit_en"] == actors.get(MASHA)["outfit_en"], "the cast is the actor, word for word")
        folder = projects.folder(pid)
        ok((folder / cast[0]["photo"]).exists() and (folder / cast[0]["face"]).exists(), "the pictures in the project")
        wrote = next(x for x in seen if "scenes" in (x["schema"].get("properties") or {}))
        ok("cast" not in wrote["schema"]["properties"] and "Character 1 (called «Маша» in the idea)" in wrote["user"] and "@Маша" not in wrote["user"],
           "the writer: no cast to invent, character 1 named, no «@»")
        ok(not any(x["images"] for x in seen), "no picture shown to the writer (no vision needed)")
        ok(MASHA in [u for u in library.usage()] and any(x["project"] == pid for x in library.usage()[MASHA]), "usage() finds the project")
        # the hero stage itself, called anyway (an older request): nothing drawn
        asyncio.run(ap._hero(job, req, pid))
        ok("TRIES" not in calls, "_hero on an actors' project: nothing drawn")
        # the face: the frames and the audit take the face panel
        proj = projects.load(pid)
        ok(frames.own_face(proj, folder / cast[0]["photo"]) == folder / cast[0]["face"], "frames: the face panel instead of a crop")
        ok(hero.face_path(proj, 0) == folder / cast[0]["face"] and hero.portrait_path(proj, 0) == folder / cast[0]["photo"], "the audit: the face; the portrait: the full picture")
        # a photo picked for the hero later: the face panel goes with the old picture
        hero._set_photo(proj["plan"], 0, "cast_new.png")
        ok("face" not in proj["plan"]["cast"][0], "a new photo: the old face panel dropped")
    finally:
        if pid:
            projects.remove(pid)
        pt.undo()


def story_two() -> None:
    print("two actors (and a start photo): a story")
    pt = Patch()
    common(pt)
    seen: list = []
    pt(writer.client, "session", fake_session(seen))
    pt(writer, "_fix_round", lambda *a, **k: asyncio.sleep(0))
    pid = None
    try:
        req = ap.Autopilot(idea="", video_model="h3", seconds=10, actors=[MASHA, REX], photo="start.png", delivery="cinema", look="live_cinema")
        ok(ap.what_of(req) == "story_start", "two actors + a photo: story_start")
        ap._check(req)
        nr = ap._story_req(req)
        ok(nr.mode == "several" and "Маша" in nr.idea and "Рекс" in nr.idea and nr.photo == "start.png" and nr.photo_start, f"several, an idea with the names: {nr.idea}")
        job = jobs.Job(id="tactor2", params={"project": None}, kind="autopilot", status="running", steps=0)
        job.started = __import__("time").time()
        pid = asyncio.run(ap._write_story(job, req, None))
        cur = projects.load(pid)
        cast = cur["plan"]["cast"]
        ok([c["actor"] for c in cast] == [MASHA, REX] and [c["name"] for c in cast] == ["Маша", "Рекс"] and cast[1]["kind"] == "animal", "both, in order")
        ok(cur["plan"]["mode"] == "several" and cur["plan"]["scenes"][0].get("start_photo") == cur["settings"]["photo"], "mode several; scene 1 starts from the photo")
        wrote = next(x for x in seen if "scenes" in (x["schema"].get("properties") or {}))
        ok("cast" not in wrote["schema"]["properties"] and "exactly 2 characters" in wrote["user"] and "«Рекс»" in wrote["user"], "the writer: exactly these two")
        ok(any(s.get("who") == [1, 2] for s in cur["plan"]["scenes"]), "`who` numbers both")
        ok(cur["settings"].get("actors") == [MASHA, REX], "the settings remember the actors («Расписать ещё раз»)")
    finally:
        if pid:
            projects.remove(pid)
        pt.undo()


def steps() -> None:
    print("«Пошагово»: POST /api/projects")
    pt = Patch()
    common(pt)
    seen: list = []
    pt(writer.client, "session", fake_session(seen))
    pt(writer, "_fix_round", lambda *a, **k: asyncio.sleep(0))
    made = []
    try:
        r = cl.post("/api/projects", {"idea": "@Петя и @Маша идут по набережной", "seconds": 10, "mode": "one", "video_model": "h3", "actors": [PETYA, MASHA],
                                      "delivery": "cinema", "look": "live_cinema"})
        ok(r.status_code == 200, f"200 ({r.status_code})")
        pid = r.json()["project"]
        made.append(pid)
        st = projects.load(pid)["settings"]
        ok(st["mode"] == "several" and st["actors"] == [PETYA, MASHA] and st["idea"] == "Петя и Маша идут по набережной", "mode several, the actors kept, «@» gone")
        run_job(r.json()["job"])
        cast = projects.load(pid)["plan"]["cast"]
        ok([c["actor"] for c in cast] == [PETYA, MASHA] and cast[0]["en"] == actors.get(PETYA)["look_en"], "the written storyboard's heroes: the actors")
        r = cl.post("/api/projects", {"idea": "Маша одна", "seconds": 10, "video_model": "h3", "actors": [MASHA], "manual": True})
        pid = r.json()["project"]
        made.append(pid)
        cast = projects.load(pid)["plan"]["cast"]
        ok(r.json()["job"] is None and cast[0]["actor"] == MASHA and (projects.folder(pid) / cast[0]["photo"]).exists(), "«Свои промты»: the heroes tab has the actor at once")
    finally:
        for p in made:
            projects.remove(p)
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def clip_one() -> None:
    print("a clip with an actor")
    pt = Patch()
    common(pt)
    got = {}
    drawn = []

    async def write_clip(plan, photo=None, folder=None):
        got.update(plan=json.loads(json.dumps(plan)), photo=photo)
        p = json.loads(json.dumps(plan))
        p.update(title_ru="Клип", style_en="live-action music video, neon light, soft haze, warm palette, shallow focus.")
        for s in p["scenes"]:
            s.update(ru="Сцена.", beats_en=["She moves to the beat in the light."], place_en="A neon-lit warehouse.")
        return p

    async def nothing(*a, **k):
        return None

    async def draw(job, pid, i, seed=None):
        drawn.append(i)
    pt(writer, "write_clip", write_clip)
    pt(llm, "session", fake_session([]))   # never a real model server here
    pt(clip_api, "group_places", nothing)
    pt(clip_api, "draw_places", nothing)
    pt(clip_api, "draw_frames", nothing)
    pt(hero, "draw", draw)
    pt(picture, "problem", lambda: None)
    made = []
    try:
        r = cl.post("/api/clips", {"song": SID, "idea": "@Маша танцует", "actors": [MASHA], "mode": "none", "look": "photo",
                                   "delivery": "cinema", "look_id": "live_cinema"})
        ok(r.status_code == 200, f"/api/clips: 200 ({r.status_code} {r.json() if r.status_code != 200 else ''})")
        pid = r.json()["project"]
        made.append(pid)
        run_job(r.json()["job"])
        plan = got["plan"]
        c = plan["cast"][0]
        ok(len(plan["cast"]) == 1 and c["actor"] == MASHA and c["en"] == actors.get(MASHA)["look_en"] and plan["mode"] == "one", "the singer is the actor (mode none -> one)")
        ok(plan["clip"]["photo"] == c["photo"] and got["photo"] is None and not projects.load(pid)["settings"].get("photo"), "the actor's picture is the singer's photo; nothing for the writer to describe")
        sing = [s for s in plan["scenes"] if s.get("shot") == "sing"]
        ok(sing and all(s.get("start_photo") == c["photo"] for s in sing), f"the singing scenes start from it ({len(sing)})")
        ok(plan["idea"] == "Маша танцует" and not drawn, "«@» gone; no singer drawn")
        # the autopilot's clip: its request
        req = ap.Autopilot(song=SID, actors=[MASHA], idea="@Маша поёт", video_model="ltx23")
        ok(ap.what_of(req) == "clip_hero" and "hero" not in ap.stages_of(req), f"clip_hero without the hero stage: {ap.stages_of(req)}")
        ap._check(req)
        cr = ap._clip_req(req, 0.0, 20.0)
        ok(cr.actors == [MASHA] and cr.mode == "one" and cr.photo is None and cr.idea.startswith("Маша поёт"), "the clip's form carries the actor")
    finally:
        for p in made:
            projects.remove(p)
        jobs.JOBS.clear()
        jobs._tasks.clear()
        pt.undo()


def estimate() -> None:
    print("the estimate")
    base = {"idea": "Девушка едет на велосипеде вдоль моря", "video_model": "h3", "seconds": 30, "ask": False}
    plain = cl.post("/api/autopilot/estimate", base).json()
    withs = cl.post("/api/autopilot/estimate", {**base, "actors": [MASHA]}).json()
    ok(plain["run"] == ["write", "hero", "places", "frames", "render"] and "hero" in plain["steps"], "no actors: the hero step, as before")
    ok(withs["what"] == "story_hero" and "hero" not in withs["run"] and "hero" not in withs["steps"] and "hero" not in withs["stages"], f"an actor: no hero step ({withs['run']})")
    ok(withs["total"] == plain["total"] - plain["stages"]["hero"], f"... the total without the hero's drawing ({withs['total']} = {plain['total']} - {plain['stages']['hero']})")
    asked = cl.post("/api/autopilot/estimate", {**base, "actors": [MASHA], "ask": True}).json()
    ok("hero" not in asked["stages"] and "storyboard" in asked["run"], "asking: no hero stop, the storyboard's stays")
    ok(cl.post("/api/autopilot/estimate", {**base, "actors": []}).json() == plain, "an empty list: the same answer as without the field")


def unchanged() -> None:
    print("no actors: as before")
    r = ap.Autopilot(idea="Лето, море, подруги едут к закату", video_model="h3", seconds=45)
    n = ap._story_req(r)
    ok(n.actors == [] and n.mode == "several" and n.photo is None, "the story's form as before")
    ok(ap._clip_req(ap.Autopilot(song=SID), 0.0, 20.0).actors == [], "the clip's form as before")
    pl = story.plan_for(story.NewProject(idea="ночной город", hero_text="высокий парень"), MODEL, None, tmp / "nofolder")
    ok(pl["cast"][0].get("from_user") and not (tmp / "nofolder").exists(), "plan_for without actors: the hero's words, nothing copied")


if __name__ == "__main__":
    try:
        understand()
        validation()
        unit()
        story_one()
        story_two()
        steps()
        clip_one()
        estimate()
        unchanged()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
