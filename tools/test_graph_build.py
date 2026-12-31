"""«Собрать граф» (POST /api/graphs/build, app/graph_build.py) and a template's inputs (GET
/api/graph/templates/{tid}/inputs) without a GPU or an LLM: each kind of the /make form built into a canvas - a story
with actors / a photo as the hero or the first frame / the hero in words, a clip with its song piece, a beat clip from
its template, a film and an episode with the form's heroes in place of the examples, any template with its inputs
filled - the nodes and wires they get, the look / LoRA / items as from_home gives them, and the misfits as 400s with
the reason. «Снять»: a writer's graph says what comes first, a template without one goes to «Снять всё» (stubbed here,
nothing is shot), an empty input it needs is refused.

    .venv\\Scripts\\python.exe tools\\test_graph_build.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import struct
import sys
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, config, graph, graph_api, graph_build, items, jobs, krea_loras, looks, loras, projects, song  # noqa: E402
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


tmp = Path(tempfile.mkdtemp(prefix="test_graph_build_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
looks.MY_FILE = tmp / "my_looks.json"
song.SONGS = tmp / "songs"
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
for k, sub in (("LORA_DIRS", "h3"), ("LTX23_LORA_DIRS", "ltx23"), ("LTX25_LORA_DIRS", "ltx25"), ("WAN_LORA_DIRS", "wan5b"),
               ("KREA_LORA_DIRS", "krea"), ("MOSS_LORA_DIRS", "moss"), ("FLUX2_LORA_DIRS", "flux2")):
    setattr(config, k, [tmp / "loras" / sub])
for lib in loras.LIBRARIES.values():
    lib._cache.clear()
krea_loras.LIBRARY._cache.clear()
cl = AsgiClient(main.app)


def fake(path: Path, keys: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({k: {"dtype": "BF16", "shape": shape, "data_offsets": [0, 0]} for k, shape in keys.items()}).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw)


def png(path: Path, color=(120, 60, 60), size=(320, 480)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


H3_KEYS = {f"diffusion_model.transformer_blocks.{i}.attn1.to_q.lora_A.weight": [16, 4096] for i in range(2)}
KREA_KEYS = {"diffusion_model.double_blocks.0.img_attn.qkv.lora_A.weight": [16, 3072]}
fake(tmp / "loras/h3/dolly.safetensors", H3_KEYS)
fake(tmp / "loras/krea/paint.safetensors", KREA_KEYS)
DOLLY, KREA = "d0/dolly.safetensors", "d0/paint.safetensors"


def make_actor(fields: dict) -> str:
    a = actors.save(fields)
    for w in ("photo", "face"):
        actors.put_image(a["id"], w, png(tmp / "src" / f"{a['id']}_{w}.png", (40, 90, 120), (512, 512)))
    return a["id"]


MARINA = make_actor({"name": "Марина", "look_en": "a woman with red hair", "look_ru": "рыжая", "kind": "person"})
MAX = make_actor({"name": "Макс", "look_en": "a man with a grey beard", "kind": "person"})
NOPIC = actors.save({"name": "Без фото", "look_en": "a tall woman"})["id"]
it = items.save({"name": "Гитара", "kind": "prop", "desc_en": "a red electric guitar", "desc_ru": "гитара"})
items.put_image(it["id"], png(tmp / "src" / "guitar.png", size=(200, 200)))
GUITAR = it["id"]
png(config.COMFY_INPUT / "hero.png")
png(config.COMFY_INPUT / "place.png", (20, 120, 40))

SID = "5e5e00000009"   # a made-up song: 100 BPM, 40 s, a drop in the loud middle
BPM, DOWN, DUR = 100.0, 0.3, 40.0


def make_song() -> None:
    d = song.SONGS / SID
    shutil.rmtree(d, ignore_errors=True)
    (d / "lyrics").mkdir(parents=True)
    with wave.open(str(d / "song.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\0\0" * int(8000 * DUR))
    beat = 60 / BPM
    beats = [round(DOWN + k * beat, 4) for k in range(int((DUR - DOWN) / beat) + 1)]
    bars = beats[::4]
    energy = [0.3 if t < 10 or t > 30 else 0.9 for t in bars]

    def sec(kind, b0, b1, e):
        return {"kind": kind, "start": bars[b0], "end": bars[b1] if b1 < len(bars) else DUR, "bar0": b0, "bar1": b1, "energy": e}
    a = {"duration": DUR, "bpm": BPM, "beat_s": beat, "bar_s": 4 * beat, "downbeat": DOWN, "beats": beats, "bars": bars,
         "bar_energy": energy, "bar_rms": energy, "sections": [sec("intro", 0, 4, 0.3), sec("drop", 4, 12, 0.9), sec("outro", 12, len(bars), 0.3)]}
    (d / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"name": "Тестовая песня.wav"}, ensure_ascii=False), encoding="utf-8")
    lines = [{"start": 10.5 + 4 * k, "end": 13.5 + 4 * k, "text": t} for k, t in enumerate(["la la love", "dance all night"])]
    (d / "lyrics" / "lyrics.json").write_text(json.dumps({"lines": lines, "language": "en", "words": []}), encoding="utf-8")


make_song()
SHOT: list = []   # the «Снять всё» calls the stub took (nothing is shot in a test)
graph_api.nodes_run = lambda pid, req: SHOT.append(pid) or {"id": "job-stub", "params": {"project": pid}}
# the heroes in words go to the queue as a «graph-llm» job: kept here, never run (no LLM in a test)
QUEUED: list = []
MODEL = SimpleNamespace(id="stand-in.gguf", name="stand-in", mmproj=None)
llm.find = lambda model=None: MODEL
jobs.submit_task = lambda kind, params, fn, estimate=30: QUEUED.append((kind, params, fn)) or SimpleNamespace(public=lambda: {"id": "llm-stub", "kind": kind, "params": params})


def build(body: dict):
    r = cl.post("/api/graphs/build", body)
    return r, (r.json() if r.body else {})


def made(body: dict, what: str) -> tuple[dict, list, list, dict]:
    r, d = build(body)
    ok(r.status_code == 200, f"{what} ({r.status_code} {r.body.decode('utf-8', 'replace')[:300]})")
    if r.status_code != 200:
        return {}, [], [], d
    g = graph.load(d["project"])
    return projects.load(d["project"]), g["nodes"], g["edges"], d


def refused(body: dict, what: str, words: tuple = ()) -> None:
    r, d = build(body)
    text = str(d.get("detail") or "")
    ok(r.status_code == 400 and all(w in text for w in words), f"refused: {what} ({r.status_code} {text[:160]})")


def of(nodes: list, t: str) -> list:
    return [n for n in nodes if n["type"] == t]


def into(edges: list, target: str, port: str) -> list[str]:
    return [e["source"] for e in edges if e["target"] == target and e["targetHandle"] == port]


# ---------------------------------------------------------------------------------------------------------------
def story() -> None:
    print("«История»")
    proj, nodes, edges, _ = made({"kind": "story", "idea": "Двое встречаются на крыше", "actors": [MARINA, MAX], "items": [GUITAR],
                                  "aspect": "1:1", "seconds": 20, "quality": "draft", "delivery": "cinema", "look": "auto",
                                  "loras": [{"id": DOLLY, "strength": 0.6}], "pic_loras": {"krea": [{"id": KREA, "strength": 0.7}]}},
                                 "a story with two actors, an item, LoRA, 1:1")
    st = proj["settings"]
    ok(st["aspect"] == "1:1" and st["quality"] == "draft" and st.get("delivery") == "cinema", "the frame, the quality, the delivery")
    ok(st.get("pic_loras", {}).get("krea") == [{"id": KREA, "strength": 0.7}], "the pictures' LoRA in the settings")
    w = of(nodes, "writer")[0]
    heroes = of(nodes, "hero")
    ok([h["data"].get("actor") for h in heroes] == [MARINA, MAX] and sorted(into(edges, w["id"], "cast")) == sorted(h["id"] for h in heroes),
       "the actors as heroes wired into the writer")
    ok(w["data"]["seconds"] == 20 and len(into(edges, w["id"], "idea")) == 1, "the writer: the length, the idea wired")
    lo = of(nodes, "lora")
    ok(len(lo) == 1 and lo[0]["data"].get("every") and lo[0]["data"]["items"] == [{"id": DOLLY, "strength": 0.6}], "one «LoRA ролика» for every scene")
    ok([n["data"].get("item") for n in of(nodes, "item")] == [GUITAR] and of(nodes, "item")[0]["data"].get("items_for") == w["id"], "the item kept for the writer")

    _, nodes, edges, _ = made({"kind": "story", "idea": "крыша", "photo": "hero.png", "photo_role": "hero", "hero_text": "в красном плаще"},
                              "a story with the photo as the hero and words")
    h = of(nodes, "hero")
    ok(len(h) == 1 and h[0]["data"].get("photo") and h[0]["data"].get("ru") == "в красном плаще", "the photo's hero with the words")
    _, nodes, edges, _ = made({"kind": "story", "idea": "крыша", "photo": "hero.png", "photo_role": "start", "actors": [MARINA]},
                              "a story with the photo as the first frame beside an actor")
    w = of(nodes, "writer")[0]
    ok(any(n["data"].get("start_for") == w["id"] and n["data"].get("file") for n in of(nodes, "photo")), "the first frame marked for the writer")
    _, nodes, _, _ = made({"kind": "story", "idea": "кот на подоконнике", "hero_text": "рыжий кот", "hero_kind": "animal"}, "a story with the hero in words")
    ok([h["data"].get("ru") for h in of(nodes, "hero")] == ["рыжий кот"] and of(nodes, "hero")[0]["data"].get("kind") == "animal", "the hero in words, an animal")
    hero_words(nodes)

    refused({"kind": "story", "idea": "x"}, "a story without an idea", ("идею",))
    refused({"kind": "story", "idea": "крыша", "photo": "hero.png", "photo_role": "hero", "actors": [MARINA]}, "a hero photo beside actors", ("первым кадром",))
    refused({"kind": "story", "idea": "крыша", "actors": [MARINA], "hero_text": "в плаще"}, "actors and the hero in words", ("своими словами",))
    refused({"kind": "story", "idea": "крыша", "song": SID}, "a story with a song", ("песни",))
    refused({"kind": "story", "idea": "крыша", "actors": [NOPIC]}, "an actor without a picture", ("нет картинки",))
    refused({"kind": "story", "idea": "крыша", "photo": "gone.png"}, "a photo that is gone", ("Фото не найдено",))
    refused({"kind": "story", "idea": "крыша", "mode": "none", "hero_text": "в плаще"}, "no people and a hero in words", ("без людей",))
    refused({"kind": "story", "idea": "крыша", "aspect": "5:4"}, "an unknown frame", ("формат",))
    refused({"kind": "story", "idea": "крыша", "video_model": "nope"}, "an unknown model", ("модель",))
    refused({"kind": "nope", "idea": "крыша"}, "an unknown kind", ("Неизвестно",))
    refused({"kind": "story", "idea": "крыша", "script": "СЦЕНА 1"}, "a screenplay outside a series", ("Серии",))


def hero_words(nodes: list) -> None:
    """The last build's hero in words: queued for its English look; the job writes it into the node."""
    hid = of(nodes, "hero")[0]["id"]
    ok(QUEUED and QUEUED[-1][0] == "graph-llm" and QUEUED[-1][1]["ids"] == [hid], "the hero in words queued for English (one LLM job)")
    seen = []

    async def look(ru, gender="", age=None, model_id=None, kind="person"):
        seen.append((ru, kind, model_id))
        return {"en": "a fluffy ginger cat", "outfit_en": "", "model": "stand-in"}
    old, writer.translate_look = writer.translate_look, look
    try:
        pid = QUEUED[-1][1]["project"]
        job = SimpleNamespace(progress={})
        asyncio.run(QUEUED[-1][2](job))
    finally:
        writer.translate_look = old
    h = graph.node(graph.load(pid), hid)
    ok(seen == [("рыжий кот", "animal", "stand-in.gguf")] and h["data"].get("en") == "a fluffy ginger cat" and h["data"]["ru"] == "рыжий кот",
       "the job wrote the English look, the Russian stays")
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    ok(graph.evaluate_node(c, hid).state == "ready", "the hero is ready for «Написать»")
    n = len(QUEUED)
    made({"kind": "story", "idea": "крыша", "actors": [MARINA]}, "a story with an actor only")
    ok(len(QUEUED) == n, "no LLM job without a hero in words")


def clip() -> None:
    print("«Клип»")
    _, nodes, edges, _ = made({"kind": "clip", "song": SID, "idea": "ночной город", "actors": [MARINA], "length": "own", "start": 8, "seconds": 20,
                               "aspect": "9:16"}, "a clip with an actor and its own piece")
    sn, w = of(nodes, "song")[0], of(nodes, "clip_writer")[0]
    ok(sn["data"]["song"] == SID and sn["data"]["length"] == "own" and sn["data"]["start"] == 8.0 and sn["data"]["seconds"] == 20.0,
       "«Песня» with its piece")
    ok(into(edges, w["id"], "song") == [sn["id"]] and [by["data"].get("actor") for by in of(nodes, "hero")] == [MARINA]
       and into(edges, w["id"], "cast") == [of(nodes, "hero")[0]["id"]], "the clip writer: the song and the actor wired")
    _, nodes, _, _ = made({"kind": "clip", "song": SID, "idea": "", "photo": "hero.png"}, "a clip with a photo hero")
    ok(of(nodes, "hero")[0]["data"].get("photo"), "the photo's hero")
    refused({"kind": "clip", "idea": "город"}, "a clip without a song", ("песня",))
    refused({"kind": "clip", "song": SID, "actors": [MARINA], "photo": "hero.png"}, "a clip with an actor and a photo (from_home would drop the photo)", ("Актёр и фото",))
    refused({"kind": "clip", "song": SID, "actors": [MARINA, MAX]}, "a clip with two actors", ("один актёр",))
    refused({"kind": "clip", "song": SID, "hero_text": "в плаще"}, "a clip with a hero in words", ("своими словами",))
    refused({"kind": "clip", "song": "000000000000"}, "an unknown song", ("Песня не найдена",))


def beat() -> None:
    print("«Бит-клип»")
    proj, nodes, edges, _ = made({"kind": "beat", "song": SID, "idea": "неоновый город", "hero_preset": "chrome", "genre": "techno",
                                  "pic_loras": {"krea": [{"id": KREA, "strength": 0.7}]}}, "a beat clip from its template")
    ok(proj.get("settings", {}).get("aspect") == "9:16", "9:16 always")
    ok({"song", "idea", "hero", "pool_writer", "beat_montage", "output"} <= {n["type"] for n in nodes}, "the template's nodes")
    sn, idea, pw = of(nodes, "song")[0], of(nodes, "idea")[0], of(nodes, "pool_writer")[0]
    ok(sn["data"].get("song") == SID and (projects.folder(proj["id"]) / sn["data"]["file"]).exists(), "the song in the project")
    ok(idea["data"]["text"] == "неоновый город" and pw["data"].get("genre") == "techno", "the idea and the genre")
    ok(proj["settings"].get("pic_loras", {}).get("krea") == [{"id": KREA, "strength": 0.7}], "the pictures' LoRA in the settings")
    _, nodes, _, _ = made({"kind": "beat", "song": SID}, "a beat clip without an idea")
    ok("Тестовая песня" in of(nodes, "idea")[0]["data"]["text"], "the song's name stands for the idea")
    refused({"kind": "beat"}, "a beat clip without a song", ("песня",))
    refused({"kind": "beat", "song": SID, "actors": [MARINA]}, "a beat clip with an actor", ("безликий",))
    refused({"kind": "beat", "song": SID, "items": [GUITAR]}, "a beat clip with an item", ("предметов",))
    refused({"kind": "beat", "song": SID, "photo": "hero.png"}, "a beat clip with a photo", ("фото",))
    refused({"kind": "beat", "song": SID, "loras": [{"id": DOLLY, "strength": 0.6}]}, "a beat clip with the video's LoRA", ("LoRA",))
    refused({"kind": "beat", "song": SID, "hero_own": True}, "an own beat hero without words", ("Опишите",))
    refused({"kind": "beat", "song": SID, "genre": "polka"}, "an unknown genre", ("жанр",))


def film() -> None:
    print("«Фильм» and «Серия»")
    _, nodes, edges, d = made({"kind": "film", "idea": "Встреча на вокзале", "actors": [MARINA], "items": [GUITAR], "seconds": 30,
                               "loras": [{"id": DOLLY, "strength": 0.5}]}, "a film with an actor in place of the two examples")
    w = of(nodes, "writer")[0]
    heroes = of(nodes, "hero")
    ok([h["data"].get("actor") for h in heroes] == [MARINA] and into(edges, w["id"], "cast") == [heroes[0]["id"]], "the actor alone is the cast")
    ok(of(nodes, "idea")[0]["data"]["text"] == "Встреча на вокзале" and w["data"]["seconds"] == 30 and w["data"]["mode"] == "auto", "the idea, the length, who")
    ok(of(nodes, "montage") and of(nodes, "output"), "the template's montage and output stay")
    ok(of(nodes, "item")[0]["data"].get("items_for") == w["id"] and of(nodes, "lora")[0]["data"].get("every"), "the item for the writer, the LoRA for every scene")
    ok(d.get("ids") and all(v in {n["id"] for n in nodes} for v in d["ids"].values() if v in {n["id"] for n in nodes}), "the template's ids mapped")
    _, nodes, _, _ = made({"kind": "film", "idea": "Встреча на вокзале"}, "a film without heroes")
    ok(len(of(nodes, "hero")) == 2, "the template's example heroes stay")
    _, nodes, _, _ = made({"kind": "film", "idea": "Встреча", "photo": "hero.png", "photo_role": "start"}, "a film with a first frame")
    w = of(nodes, "writer")[0]
    ok(any(n["data"].get("start_for") == w["id"] for n in of(nodes, "photo")) and len(of(nodes, "hero")) == 2, "the first frame for the writer; the examples stay")
    refused({"kind": "film"}, "a film without an idea", ("идею",))

    _, nodes, edges, _ = made({"kind": "series", "idea": "Утро на кухне", "actors": [MARINA, MAX], "world": "Маленькая квартира", "characters": "Марина и Макс — соседи",
                               "name": "Соседи", "seconds": 40, "loras": [{"id": DOLLY, "strength": 0.5}]}, "an episode with two actors")
    sp, sv = of(nodes, "screenplay")[0], of(nodes, "series")[0]
    ok(sp["data"].get("text") == "" and sp["data"]["seconds"] == 40, "the example screenplay goes, the length is set")
    ok(sv["data"]["title"] == "Соседи" and sv["data"]["world"] == "Маленькая квартира" and sv["data"]["characters"].startswith("Марина"), "the series bible")
    ok(sorted(into(edges, sp["id"], "cast")) == sorted(h["id"] for h in of(nodes, "hero")) and len(of(nodes, "hero")) == 2, "the actors wired into the screenplay")
    _, nodes, _, _ = made({"kind": "series", "template": "series-cartoon", "script": "СЦЕНА 1. Кухня.\nМАША: Где сыр?"}, "a cartoon episode from an own screenplay")
    ok(of(nodes, "screenplay")[0]["data"]["text"].startswith("СЦЕНА 1. Кухня") and of(nodes, "idea")[0]["data"]["text"] == "", "the own screenplay, the example idea gone")
    refused({"kind": "series", "idea": "Утро", "items": [GUITAR]}, "an episode with items", ("предметы",))
    refused({"kind": "series", "idea": "Утро", "photo": "hero.png", "photo_role": "start"}, "an episode with a first frame", ("первого кадра",))
    refused({"kind": "series"}, "an episode with neither idea nor screenplay", ("идею",))
    refused({"kind": "series", "template": "film", "idea": "Утро"}, "an episode from another template", ("шаблонов",))


def template() -> None:
    print("«Из шаблона» and a template's inputs")
    r = cl.get("/api/graph/templates/outfit-place/inputs")
    d = r.json()
    ok(r.status_code == 200 and [x["node"] for x in d["inputs"]] == ["ph1", "ph2", "ph3", "p1", "p2"] and all(x["expects"] == "photo" for x in d["inputs"][:3])
       and all(x["filled"] for x in d["inputs"][3:]) and not d["writer"], "outfit-place: three photos to give first, then two prompts with examples, no writer")
    d = cl.get("/api/graph/templates/music-video/inputs").json()
    ok("h" not in [x["node"] for x in d["inputs"]] and d["inputs"][0]["node"] == "tr", "music-video: the spare hero is no input, the empty track first")
    d = cl.get("/api/graph/templates/writer/inputs").json()
    ok({x["expects"] for x in d["inputs"]} == {"text", "hero"} and d["writer"], "writer: an idea and a hero")
    d = cl.get("/api/graph/templates/fashion-walk/inputs").json()
    ok(next(x for x in d["inputs"] if x["type"] == "song")["optional"] and not next(x for x in d["inputs"] if x["type"] == "photo")["optional"],
       "fashion-walk: the song may stay empty, the photo may not")
    d = cl.get("/api/graph/templates/chain-3/inputs").json()
    ok(len(d["inputs"]) == 3 and all(x["filled"] and x.get("example") for x in d["inputs"]), "chain-3: three prompts with examples")
    ok(cl.get("/api/graph/templates/nope/inputs").status_code == 404, "an unknown template: 404")

    proj, nodes, edges, d = made({"kind": "template", "template": "outfit-place", "aspect": "9:16",
                                  "fill": {"ph1": "hero.png", "ph2": "hero.png", "ph3": "place.png"}, "loras": [{"id": DOLLY, "strength": 0.5}]},
                                 "outfit-place with its three photos")
    ok(all(n["data"].get("file") for n in of(nodes, "photo")), "every photo node holds its picture")
    lo = of(nodes, "lora")
    ok(len(lo) == 1 and sorted(e["target"] for e in edges if e["source"] == lo[0]["id"]) == sorted(n["id"] for n in of(nodes, "scene")),
       "the video's LoRA wired into the template's scenes")
    _, nodes, edges, d = made({"kind": "template", "template": "writer", "fill": {"i": "Гроза над морем", "h": {"actor": MAX}}, "items": [GUITAR]},
                              "writer with an idea and an actor")
    w = of(nodes, "writer")[0]
    ok(of(nodes, "idea")[0]["data"]["text"] == "Гроза над морем" and of(nodes, "hero")[0]["data"].get("actor") == MAX, "the idea and the actor")
    ok(of(nodes, "item")[0]["data"].get("items_for") == w["id"], "the item kept for the template's writer")
    _, nodes, _, _ = made({"kind": "template", "template": "song-clip", "fill": {"song": {"song": SID, "length": "best", "seconds": 30},
                                                                                    "hero": {"text": "девушка в жёлтом", "kind": "person"}}},
                          "song-clip with a song piece and a hero in words")
    ok(of(nodes, "song")[0]["data"]["song"] == SID and of(nodes, "song")[0]["data"]["length"] == "best" and of(nodes, "hero")[0]["data"].get("ru") == "девушка в жёлтом",
       "the song's piece and the words")
    _, nodes, _, _ = made({"kind": "template", "template": "chain-3", "fill": {"p1": "A cat on a roof"}}, "chain-3 with its first prompt")
    p1 = next(n for n in of(nodes, "prompt") if n["data"].get("title") == "Сцена 1")
    ok(p1["data"]["text"] == "A cat on a roof", "the prompt replaced")
    _, nodes, _, _ = made({"kind": "template", "template": "music-video", "fill": {"tr": SID}}, "music-video with a library song as its track")
    ok(of(nodes, "track")[0]["data"].get("file", "").startswith("song_"), "the track is the song's file")
    d = cl.get("/api/graph/templates/item-ad/inputs").json()
    x = next((x for x in d["inputs"] if x["expects"] == "item"), None)
    ok(x and not x["filled"] and not x["optional"] and d["inputs"][0] is x, "item-ad: the item is a field, the first to give")
    _, nodes, _, _ = made({"kind": "template", "template": "item-ad", "fill": {x["node"]: GUITAR}}, "item-ad with a Library item")
    ok(of(nodes, "item")[0]["data"].get("item") == GUITAR, "the item is in the node")
    refused({"kind": "template", "template": "item-ad", "fill": {x["node"]: "nope"}}, "an unknown item", ("Нет такого предмета",))
    refused({"kind": "template", "template": "item-ad", "fill": {x["node"]: 7}}, "a number for an item", ("выберите предмет",))
    refused({"kind": "template", "template": "item-ad", "shoot": True}, "«Снять» without the item", ("Не хватает", "Предмет"))
    refused({"kind": "template"}, "no template chosen", ("шаблон",))
    refused({"kind": "template", "template": "outfit-place", "fill": {"zz": "hero.png"}}, "an unknown field", ("нет такого поля",))
    refused({"kind": "template", "template": "outfit-place", "fill": {"ph1": "gone.png"}}, "a photo that is gone", ("Фото не найдено",))
    refused({"kind": "template", "template": "outfit-place", "items": [GUITAR]}, "items in a template without a writer", ("нет сценариста",))
    refused({"kind": "template", "template": "writer", "actors": [MARINA]}, "the general cast beside a template", ("свои поля",))
    refused({"kind": "template", "template": "writer", "fill": {"h": {"actor": NOPIC}}}, "an actor without a picture in a hero field", ("нет картинки",))
    refused({"kind": "template", "template": "writer", "fill": {"i": 5}}, "a number for a text", ("нужен текст",))


def shoot() -> None:
    print("«Снять»")
    SHOT.clear()
    _, _, _, d = made({"kind": "template", "template": "outfit-place", "fill": {"ph1": "hero.png", "ph2": "hero.png", "ph3": "place.png"}, "shoot": True},
                      "outfit-place filled, shot at once")
    ok(d.get("job", {}).get("id") == "job-stub" and SHOT == [d["project"]], "«Снять всё» of the new graph")
    _, _, _, d = made({"kind": "story", "idea": "крыша", "shoot": True}, "a story with «Снять»")
    ok(d.get("job") is None and "Написать" in d.get("run_error", "") and len(SHOT) == 1, "a writer's graph: what comes first, nothing shot")
    _, _, _, d = made({"kind": "template", "template": "fashion-walk", "fill": {"ph": "hero.png"}, "shoot": True}, "fashion-walk without its optional song")
    ok(d.get("job", {}).get("id") == "job-stub", "the optional song does not hold the shoot")
    n0 = len(list(projects.ROOT.iterdir()))
    refused({"kind": "template", "template": "outfit-place", "fill": {"ph1": "hero.png"}, "shoot": True}, "«Снять» with photos missing", ("Не хватает", "Одежда"))
    ok(len(list(projects.ROOT.iterdir())) == n0, "the half-filled canvas goes")


story()
clip()
beat()
film()
template()
shoot()
shutil.rmtree(tmp, ignore_errors=True)
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
