"""The «Библиотека» page's server side (app/library.py and its routes) without a GPU or an LLM: the song list with the
projects that use each song, the actors' list (used / has_sheet / has_photo), the candidates (heroes of the projects that
are not in the library), a photo's face check, the translation of an actor's text (a stand-in writer) and the describe job
(a stand-in submit).

    .venv\\Scripts\\python.exe tools\\test_library_api.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, actors_api, checks, clip_api, config, jobs, library, projects, song  # noqa: E402
from app.llm import client as llm  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def status(fn, *args, **kw):
    try:
        asyncio.run(fn(*args, **kw)) if asyncio.iscoroutinefunction(fn) else fn(*args, **kw)
        return 200
    except Exception as e:  # HTTPException
        return getattr(e, "status_code", 500)


tmp = Path(tempfile.mkdtemp(prefix="test_library_"))
config.DATA_DIR = tmp
song.SONGS = tmp / "songs"
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()


def png(path: Path, size=(320, 200), color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def put_project(pid: str, name: str, updated: float, plan=None, graph=None) -> Path:
    d = projects.ROOT / pid
    d.mkdir()
    (d / "project.json").write_text(json.dumps({"id": pid, "name": name, "updated": updated, "plan": plan, "settings": {}}), encoding="utf-8")
    if graph is not None:
        (d / "graph.json").write_text(json.dumps(graph), encoding="utf-8")
    return d


def put_song(sid: str, name: str, duration: float, lyrics: bool = False) -> None:
    d = song.SONGS / sid
    d.mkdir(parents=True)
    (d / "song.wav").write_bytes(b"RIFF")
    (d / "meta.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    (d / "analysis.json").write_text(json.dumps({"duration": duration}), encoding="utf-8")
    if lyrics:
        (d / "lyrics").mkdir()
        (d / "lyrics" / "lyrics.json").write_text("{}", encoding="utf-8")


print("actors and projects")
masha = actors.save({"name": "Маша", "look_en": "a woman with long dark hair", "look_ru": "девушка"})
png(actors.folder(masha["id"]) / "photo.png", (300, 300))
png(actors.folder(masha["id"]) / "turn.png", (600, 300))
kot = actors.save({"name": "Кот", "kind": "animal", "look_en": "a ginger cat"})
put_song("aaaaaaaaaaaa", "Neon Samurai - PHONK - take-s42.wav", 61.5, lyrics=True)
put_song("bbbbbbbbbbbb", "Старая песня.mp3", 120.0)
import os  # noqa: E402
os.utime(song.SONGS / "bbbbbbbbbbbb" / "meta.json", (1_700_000_000, 1_700_000_000))   # the older one

graph_nodes = {"nodes": [
    {"id": "h1", "type": "hero", "data": {"title": "Линked", "actor": masha["id"], "en": "a woman with long dark hair", "photo": "p1.png"}},
    {"id": "h2", "type": "hero", "data": {"title": "Свободный", "en": "a bald monk", "ru": "лысый монах", "photo": "p2.png", "kind": "person"}},
    {"id": "h3", "type": "hero", "data": {"title": "Без фото", "en": "nobody"}},
    {"id": "s1", "type": "song", "data": {"song": "aaaaaaaaaaaa"}}], "edges": []}
d1 = put_project("20260101-000001-aaaa", "Старый", 1000.0, plan={"cast": [
    {"title": "Кара", "en": "a girl in red", "ru": "девочка", "photo": "c0.png", "kind": "person"},
    {"title": "Взят", "en": "A woman with   long dark hair", "photo": "c1.png"}]}, graph=graph_nodes)
png(d1 / "p1.png"), png(d1 / "p2.png"), png(d1 / "c0.png"), png(d1 / "c1.png")
d2 = put_project("20260102-000002-bbbb", "Новый", 2000.0, plan={"cast": [], "song": "aaaaaaaaaaaa", "hero": masha["id"]})
d3 = put_project("20260103-000003-cccc", "Без героев", 3000.0)

print("songs list")
sl = library.songs_list()
ok([s["id"] for s in sl] == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"], "newest first")
s0 = sl[0]
ok(s0["title"] == "Neon Samurai" and s0["duration"] == 61.5 and s0["has_lyrics"] is True and s0["created"], "title, duration, has_lyrics, created")
ok(sorted(u["project"] for u in s0["used"]) == ["20260101-000001-aaaa", "20260102-000002-bbbb"] and {"project", "name"} == set(s0["used"][0]), "used: both projects that mention the song")
ok(sl[1]["used"] == [] and sl[1]["has_lyrics"] is False, "an unused song: no projects")
ok(clip_api.list_songs() == sl, "the route function returns the list")
paths = main.app.openapi()["paths"]
ok("get" in paths.get("/api/songs", {}) and "get" in paths.get("/api/songs/{sid}", {}), "GET /api/songs next to GET /api/songs/{sid}")

print("actors list")
al = actors_api.actors_list()["actors"]
am = next(a for a in al if a["id"] == masha["id"])
ok(am["has_photo"] and am["has_sheet"] and am["name"] == "Маша" and "images" in am and "look_en" in am, "has_photo, has_sheet, the old fields kept")
ok(sorted(u["project"] for u in am["used"]) == ["20260101-000001-aaaa", "20260102-000002-bbbb"], "used: projects that mention the actor id")
ak = next(a for a in al if a["id"] == kot["id"])
ok(not ak["has_photo"] and not ak["has_sheet"] and ak["used"] == [], "an actor with nothing: false, false, []")
sd = actors.series_root("s1")
sa = actors.save({"name": "Серийный"}, sd)
ok(actors_api.actors_list("s1")["actors"][0]["has_sheet"] is False, "?series= has the fields too")
# the cache follows a change of a project's file
(d3 / "project.json").write_text(json.dumps({"id": d3.name, "name": "Без героев", "updated": 3001.0, "note": kot["id"]}), encoding="utf-8")
ok([u["name"] for u in next(a for a in actors_api.actors_list()["actors"] if a["id"] == kot["id"])["used"]] == ["Без героев"], "used follows an edited project (cache by mtime/size)")

print("candidates")
cs = actors_api.actor_candidates()
ok([(c["project"], c["node"], c["cast"]) for c in cs] == [("20260101-000001-aaaa", None, 0), ("20260101-000001-aaaa", "h2", None)],
   f"free graph hero + free cast hero only: {[(c['node'], c['cast']) for c in cs]}")
ok(all(c["image"].startswith("/api/projects/20260101-000001-aaaa/files/") for c in cs), "image: a URL of the project's files")
c0 = next(c for c in cs if c["node"] == "h2")
ok(c0["name"] == "Свободный" and c0["kind"] == "person" and c0["look_ru"] == "лысый монах" and c0["look_en"] == "a bald monk" and c0["project_name"] == "Старый" and c0["updated"], "the fields")
ok(not any(c["node"] in ("h1", "h3") or c["cast"] == 1 for c in cs), "linked to an actor, without a picture, and the same look as an actor's: left out")
names = actors_api.actor_from_hero(actors_api.FromHero(project="20260101-000001-aaaa", node="h2", name="Монах"))["name"]
ok(names == "Монах" and [c["node"] for c in actors_api.actor_candidates() if c["node"]] == [], "taken with from-hero: it is not a candidate any more")
order = list(main.app.openapi()["paths"])
ok(order.index("/api/actors/candidates") < order.index("/api/actors/{aid}/check") and "/api/actors/translate" in order and "/api/actors/{aid}/describe" in order, "the fixed routes exist")
ok("/api/actors/{aid}" not in order or "get" not in main.app.openapi()["paths"]["/api/actors/{aid}"], "no GET /api/actors/{aid} that would take «candidates»")

print("photo check")
noface = png(tmp / "noface.png", (500, 400), (30, 90, 30))
face_model = ROOT / "data" / "models" / "face" / "yunet.onnx"
checks.FACE_DIR = tmp / "no-model"   # no model file: faces = -1 and a warn note, no download
r = library.photo_check(noface)
ok(r["faces"] == -1 and r["ok"] is False and r["notes"][0]["level"] == "warn" and r["w"] == 500 and r["h"] == 400, "no detector model: faces -1, a warn note")
if face_model.exists():
    checks.FACE_DIR = tmp / "face"
    checks.FACE_DIR.mkdir()
    shutil.copyfile(face_model, checks.FACE_DIR / "yunet.onnx")
    r = library.photo_check(noface)
    ok(r["faces"] == 0 and r["face_px"] == 0 and r["ok"] is False and r["notes"][0]["level"] == "warn" and "животное" in r["notes"][0]["text"], "a picture with no face: 0, a soft warn note")
else:
    print("  --  no YuNet model on this machine: the no-face run is skipped")
orig = library.detect_faces
library.detect_faces = lambda p: [(10, 10, 100, 120)]
r = library.photo_check(noface)
ok(r["faces"] == 1 and r["face_px"] == 120 and not r["ok"] and [n["level"] for n in r["notes"]] == ["ok", "warn"] and "мелкое" in r["notes"][1]["text"], "one small face: ok + «Лицо мелкое»")
library.detect_faces = lambda p: [(0, 0, 300, 400), (310, 0, 300, 300)]
r = library.photo_check(noface)
ok(r["faces"] == 2 and r["face_px"] == 400 and not r["ok"] and "Вырезать героя" in r["notes"][0]["text"], "two faces: «Вырезать героя»")
library.detect_faces = lambda p: [(0, 0, 300, 400)]
r = library.photo_check(noface)
ok(r["ok"] is True and r["notes"] == [{"level": "ok", "text": r["notes"][0]["text"]}], "one big face: ok")
library.detect_faces = lambda p: []
r = library.photo_check(noface, "creature")
ok(r["ok"] is True and r["faces"] == 0 and r["notes"][0]["level"] == "ok", "a creature with no face: ok, an ok-level note")
r = library.photo_check(noface, "person")
ok(r["ok"] is False and r["notes"][0]["level"] == "warn", "a person with no face: still a warn")
library.detect_faces = lambda p: [(0, 0, 300, 400)]
ok(status(actors_api.actor_check, kot["id"]) == 400, "check: an actor without a photo is 400")
chk = asyncio.run(actors_api.actor_check(masha["id"]))
ok(chk["faces"] == 1 and chk["w"] == 300, "GET check on the actor's photo")


class Upload:
    filename = "p.png"

    def __init__(self, path):
        self.data = path.read_bytes()

    async def read(self, n):
        d, self.data = self.data, b""
        return d


up = asyncio.run(actors_api.actor_photo(kot["id"], Upload(noface)))
ok(up["id"] == kot["id"] and up["check"]["faces"] == 1 and "images" in up, "POST photo: the actor and a `check`")
library.detect_faces = orig

print("translate")
calls = []


async def fake_translate(text, to, field, kind="person", model_id=None):
    calls.append((text, to, field, kind))
    return "EN:" + text


library.translate_text = fake_translate
res = asyncio.run(actors_api.actor_translate(actors_api.TranslateBody(text="рыжий кот", to="en", field="look", kind="animal")))
ok(res == {"text": "EN:рыжий кот"} and calls == [("рыжий кот", "en", "look", "animal")], "translate: {text}, the field and kind passed")
try:
    actors_api.TranslateBody(text="x", to="de")
    ok(False, "to must be en / ru")
except Exception:
    ok(True, "to must be en / ru")


async def no_llm(*a, **k):
    raise llm.LLMError("нет модели")


library.translate_text = no_llm
ok(status(actors_api.actor_translate, actors_api.TranslateBody(text="x", to="ru", field="voice")) == 400, "no writer model: HTTP 400")
# the real function: a look RU -> EN goes through writer.translate_look, the rest through the writer's JSON chat
import importlib  # noqa: E402
library = importlib.reload(library)
from app.llm import writer  # noqa: E402


async def fake_look(ru, gender="", age=None, model_id=None, kind="person"):
    return {"en": "look of " + ru, "outfit_en": "x", "model": "m"}


writer.translate_look = fake_look
ok(asyncio.run(library.translate_text("рыжий", "en", "look", "animal")) == "look of рыжий", "look RU->EN: translate_look")

print("describe")
submitted = []


class FakeJob:
    def __init__(self, kind, params, fn):
        self.kind, self.params, self.fn = kind, params, fn

    def public(self):
        return {"id": "job1", "kind": self.kind, "params": self.params, "status": "queued"}


jobs.submit_task = lambda kind, params, fn, estimate=0: submitted.append(FakeJob(kind, params, fn)) or submitted[-1]
fake_model = SimpleNamespace(id="m1", name="Writer", mmproj="x.gguf")
llm.find = lambda mid=None: fake_model
from app.llm import describe  # noqa: E402


async def fake_describe(image, model_id=None, seed=1, kind="person"):
    return {"en": "a woman", "ru": "женщина", "outfit_en": "a coat", "outfit_ru": "пальто", "gender": "female", "age": 30, "kind_seen": kind}


describe.describe = fake_describe
before = dict(actors.get(masha["id"]))
job = actors_api.actor_describe(masha["id"])
ok(job["kind"] == "describe" and job["params"]["actor"] == masha["id"] and job["status"] == "queued", "a describe job is submitted")
res = asyncio.run(submitted[-1].fn(None))
ok(res["look_en"] == "a woman" and res["look_ru"] == "женщина" and res["outfit_en"] == "a coat" and res["outfit_ru"] == "пальто", "the job's result: look_en / look_ru / outfit_en / outfit_ru")
ok(actors.get(masha["id"]) == before, "the actor is not changed by the job")
ok(status(actors_api.actor_describe, bare := actors.save({"name": "Пустой"})["id"]) == 400, "describe: no photo is 400")
fake_model.mmproj = ""
ok(status(actors_api.actor_describe, masha["id"]) == 400, "describe: a model that can't see pictures is 400")
ok(status(actors_api.actor_describe, "nope") == 404, "describe: unknown actor is 404")

print("FAILED" if failed else "all ok")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if failed else 0)
