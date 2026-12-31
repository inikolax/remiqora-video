"""The bridges to the canvas (the creation flow's stage 5) without a GPU or an LLM:

- a video -> a graph (POST /api/projects/{pid}/to-graph, graph_io.from_storyboard): the heroes with a picture as «Герой»
  nodes giving the scenes their faces, the video's LoRA as lora_catalog.applied has them (by hand, from the look, from the
  actor) in one «LoRA» node, a scene's own additions in its own, the catalogued trigger in the prompt, the look and the
  pictures' LoRA in the settings, the link back (from_storyboard) - and every scene's key the storyboard's own, so its
  shots are found;
- the home -> a graph (POST /api/graphs/from-home, graph_io.from_home): the idea, the actors as «Герой» nodes with
  `actor`, the photo as a hero or a first frame, the writer with the length, who and the music, a clip's «Песня» with its
  piece and «Сценарист клипа», the look («Мой вид» as its snapshot), the frame (1:1 too), the quality, the model, the
  LoRA (by hand + the look's and the actors' for this model) - and the contradictory pairs refused or left out;
- a «LoRA» node marked `every` wired into the scenes a writer lays out (graph.wire_every_lora).

    .venv\\Scripts\\python.exe tools\\test_graph_bridge.py
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, config, graph, krea_loras, lora_catalog, looks, loras, projects, render, song  # noqa: E402
from app.planner import check  # noqa: E402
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


tmp = Path(tempfile.mkdtemp(prefix="test_graph_bridge_"))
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


def fake(path: Path, keys: dict, meta: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = {k: {"dtype": "BF16", "shape": shape, "data_offsets": [0, 0]} for k, shape in keys.items()}
    if meta:
        head["__metadata__"] = meta
    raw = json.dumps(head).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw)


def png(path: Path, color=(120, 60, 60), size=(320, 480)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


H3_KEYS = {"diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight": [16, 5376], "diffusion_model.blocks.0.attn.qkv_proj.lora_B.weight": [16000, 16]}
KREA_KEYS = {"blocks.0.attn.wq.lora_A.weight": [16, 6144], "blocks.0.attn.wq.lora_B.weight": [6144, 16]}
FLUX_KEYS = {"double_blocks.0.img_attn.qkv.lora_A.weight": [16, 3072], "double_blocks.0.img_attn.qkv.lora_B.weight": [9216, 16]}
fake(tmp / "loras/h3/portra.safetensors", H3_KEYS)
fake(tmp / "loras/h3/marina.safetensors", H3_KEYS)
fake(tmp / "loras/h3/dolly.safetensors", H3_KEYS)
fake(tmp / "loras/krea/paint.safetensors", KREA_KEYS)
fake(tmp / "loras/flux2/style.safetensors", FLUX_KEYS)
PORTRA, MARINA, DOLLY = "d0/portra.safetensors", "d0/marina.safetensors", "d0/dolly.safetensors"
KREA, FLUX = "d0/paint.safetensors", "flux2:d0/style.safetensors"
# the look's LoRA inserts its trigger (a catalogued one with the flag): the shooting puts it into the prompt
cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": PORTRA, "name": "Portra", "type": "style", "trigger": "portra film", "insert_trigger": True})
LOOK = cl.post("/api/looks/mine", {"name": "Тёплая плёнка", "base": "live_cinema", "own": "мягкий свет",
                                   "loras": [{"model": "h3", "id": PORTRA, "strength": 0.8}]}).json()["id"]


def make_actor(fields: dict) -> str:
    a = actors.save(fields)
    for w in ("photo", "face"):
        actors.put_image(a["id"], w, png(tmp / "src" / f"{a['id']}_{w}.png", (40, 90, 120), (512, 512)))
    return a["id"]


MARINA_A = make_actor({"name": "Марина", "look_en": "a woman with red hair", "look_ru": "рыжая", "kind": "person",
                      "loras": [{"model": "h3", "id": MARINA, "strength": 0.9}, {"model": "krea", "id": KREA, "strength": 0.6}]})
MAX_A = make_actor({"name": "Макс", "look_en": "a man with a grey beard", "kind": "person"})
png(config.COMFY_INPUT / "hero.png")

SID = "5e5e00000003"   # a made-up song (tools/test_home_actors.py's): 100 BPM, 40 s, words in the loud middle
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


def gnodes(pid: str) -> tuple[dict, list, list]:
    g = graph.load(pid)
    return {n["id"]: n for n in g["nodes"]}, g["nodes"], g["edges"]


def into(edges: list, target: str, port: str) -> list[str]:
    return [e["source"] for e in edges if e["target"] == target and e["targetHandle"] == port]


# ---------------------------------------------------------------------------------------------------------------
def video_to_graph() -> None:
    print("a video -> a graph: cast, look, LoRA, the same keys")
    proj = projects.create({"aspect": "9:16", "quality": "draft", "video_model": "h3", "pic_loras": {"flux2": [{"id": FLUX, "strength": 0.7}]},
                            "loras": [{"id": DOLLY, "strength": 0.5}]})
    folder = projects.folder(proj["id"])
    png(folder / "cast_marina.png", (200, 100, 50))
    c, _, _ = actors.member_data(MARINA_A)
    c = {**c, "photo": "cast_marina.png"}
    plan = {"mode": "one", "seconds": 10, "style_en": "Cinematic.", "audio_en": "", "ref_photo": True,
            "scenes": [{"index": 0, "id": "s0", "kind": "new", "beats_en": ["She walks."], "ru": "идёт", "seed": 11, "who": [1],
                        "lora_extra": [{"id": DOLLY, "strength": 1.1}]},
                       {"index": 1, "id": "s1", "kind": "new", "beats_en": ["She stops."], "ru": "стоит", "seed": 12, "who": [1]}],
            "cast": [c]}
    looks.choose(plan, "cinema", LOOK, "")
    proj["plan"] = check.plan(plan)
    proj = projects.save(proj)
    applied = lora_catalog.applied(proj)
    ok({x["id"] for x in applied} == {DOLLY, PORTRA, MARINA}, f"the video's LoRA: by hand, from the look, from the actor ({applied})")

    r = cl.post(f"/api/projects/{proj['id']}/to-graph", {})
    ok(r.status_code == 200, f"to-graph ({r.status_code} {r.body.decode("utf-8", "replace")[:300]})")
    gp = projects.load(r.json()["project"])
    by, nodes, edges = gnodes(gp["id"])
    st = gp["settings"]
    ok(st.get("from_storyboard") == proj["id"] and st.get("cache_from") == [proj["id"]], "the way back and the storyboard's cache")
    ls = st.get("look_src") or {}
    ok(st.get("aspect") == "9:16" and ls.get("look") == LOOK and (ls.get("look_mine") or {}).get("name") == "Тёплая плёнка" and "delivery" not in st,
       "the frame, and the look as the record it came with (its words are in the prompts, not a «Стиль проекта» on top)")
    ok(st.get("pic_loras") == {"flux2": [{"id": FLUX, "strength": 0.7}]}, "the pictures' LoRA kept")
    heroes = [n for n in nodes if n["type"] == "hero"]
    ok(len(heroes) == 1 and heroes[0]["data"]["title"] == "Марина" and heroes[0]["data"].get("en") and heroes[0]["data"].get("photo"),
       "the hero with a picture: a «Герой» node, its look and picture")
    ok((projects.folder(gp["id"]) / heroes[0]["data"]["photo"]).read_bytes() == (folder / "cast_marina.png").read_bytes(), "the picture's very bytes")
    scenes = sorted((n for n in nodes if n["type"] == "scene"), key=lambda n: n["data"]["title"])
    ok(all(heroes[0]["id"] in into(edges, s["id"], "faces") for s in scenes), "the hero gives every scene its face (Ref2VA)")
    loras_n = {n["id"]: n for n in nodes if n["type"] == "lora"}
    video_n = [n for n in loras_n.values() if n["data"].get("every")]
    ok(len(video_n) == 1 and {x["id"] for x in video_n[0]["data"]["items"]} == {DOLLY, PORTRA, MARINA}, "one «LoRA ролика» node with all three, «для всех сцен»")
    s0, s1 = scenes
    l0, l1 = into(edges, s0["id"], "lora"), into(edges, s1["id"], "lora")
    ok(l1 == [video_n[0]["id"]], "a plain scene: the video's LoRA node")
    own = loras_n.get(l0[0]) if len(l0) == 1 else None
    ok(own is not None and not own["data"].get("every") and {(x["id"], x["strength"]) for x in own["data"]["items"]} >= {(DOLLY, 1.1), (PORTRA, 0.8), (MARINA, 0.9)},
       "a scene with its own addition: its own LoRA node, the addition's strength winning")
    prompts_ = {e["target"]: by[e["source"]]["data"]["text"] for e in edges if e["targetHandle"] == "prompt"}
    ok(all(prompts_[s["id"]].startswith("portra film.") for s in scenes), "the catalogued trigger first in every prompt, as the shooting puts it")
    # the keys: the graph's scene is the storyboard's shot
    pre = render.preview(proj)
    c2 = graph.Ctx(gp, graph.load(gp["id"]))
    keys = [graph.evaluate_node(c2, s["id"]).key for s in scenes]
    ok(keys == pre["keys"][:2], f"every scene's key is the storyboard's: its shots are found ({keys} / {pre['keys'][:2]})")


def home_story() -> None:
    print("the home -> a canvas: a story with actors, a look, LoRA, 1:1")
    body = {"what": "story_hero", "idea": "Двое встречаются на крыше @Марина", "actors": [MARINA_A, MAX_A], "aspect": "1:1", "seconds": 20, "mode": "auto",
            "music": "тихое пианино", "video_model": "h3", "quality": "draft", "delivery": "cinema", "look": LOOK, "look_own": "",
            "loras": [{"id": DOLLY, "strength": 0.6}], "pic_loras": {"flux2": [{"id": FLUX, "strength": 0.8}]}}
    r = cl.post("/api/graphs/from-home", body)
    ok(r.status_code == 200, f"from-home ({r.status_code} {r.body.decode("utf-8", "replace")[:300]})")
    gp = projects.load(r.json()["project"])
    by, nodes, edges = gnodes(gp["id"])
    st = gp["settings"]
    ok(gp.get("type") == "graph" and st["aspect"] == "1:1" and st["quality"] == "draft", "a graph project, 1:1, the draft quality")
    ok(st.get("delivery") == "cinema" and st.get("look") == LOOK and (st.get("look_mine") or {}).get("name") == "Тёплая плёнка", "the look and «Мой вид»'s snapshot")
    ok(st.get("pic_loras", {}).get("flux2") == [{"id": FLUX, "strength": 0.8}] and st.get("pic_loras", {}).get("krea") == [{"id": KREA, "strength": 0.6}],
       "the pictures' LoRA: by hand + the actor's Krea one")
    idea = next(n for n in nodes if n["type"] == "idea")
    ok(idea["data"]["text"] == body["idea"], "the idea as typed")
    heroes = [n for n in nodes if n["type"] == "hero"]
    ok([h["data"].get("actor") for h in heroes] == [MARINA_A, MAX_A] and heroes[0]["data"]["title"] == "Марина", "the actors as «Герой» nodes with `actor`, in order")
    w = next(n for n in nodes if n["type"] == "writer")
    ok(w["data"]["seconds"] == 20 and w["data"]["mode"] == "auto" and w["data"].get("music") == "тихое пианино" and w["data"]["ref_photo"],
       "the writer: the length, who, the music, faces from the pictures")
    ok(into(edges, w["id"], "idea") == [idea["id"]] and sorted(into(edges, w["id"], "cast")) == sorted(h["id"] for h in heroes), "wired: idea and cast")
    lo = [n for n in nodes if n["type"] == "lora"]
    ok(len(lo) == 1 and lo[0]["data"].get("every") and {x["id"] for x in lo[0]["data"]["items"]} == {DOLLY, PORTRA, MARINA},
       "one «LoRA ролика» for every scene: by hand + the look's + the actor's (H3)")
    c = graph.Ctx(gp, graph.load(gp["id"]))
    ok(c.by[heroes[0]["id"]]["data"].get("en") == "a woman with red hair", "the hero node reads the actor from the Library")
    # an LTX video: the H3 LoRA of the look and the actor do not come
    r = cl.post("/api/graphs/from-home", {**body, "video_model": "ltx23", "loras": []})
    if r.status_code == 200:
        _, n2, _ = gnodes(r.json()["project"])
        ok(not [n for n in n2 if n["type"] == "lora"], "another model's family: no foreign LoRA node")
    else:
        ok(r.status_code == 400, "LTX 2.3 not offered here: refused")


def home_clip() -> None:
    print("the home -> a canvas: a clip")
    body = {"what": "clip_hero", "song": SID, "idea": "ночной город", "actors": [MARINA_A], "photo": "hero.png", "aspect": "9:16",
            "length": "own", "start": 8.0, "seconds": 20, "video_model": "h3", "quality": "final"}
    r = cl.post("/api/graphs/from-home", body)
    ok(r.status_code == 200, f"a clip with an actor and a photo: no 400, the actor is the hero ({r.status_code} {r.body.decode("utf-8", "replace")[:300]})")
    gp = projects.load(r.json()["project"])
    by, nodes, edges = gnodes(gp["id"])
    sn = next(n for n in nodes if n["type"] == "song")
    ok(sn["data"]["song"] == SID and sn["data"]["length"] == "own" and sn["data"]["start"] == 8.0 and sn["data"]["seconds"] == 20.0
       and (projects.folder(gp["id"]) / sn["data"]["file"]).exists(), "«Песня»: the song, its own piece, the file in the project")
    w = next(n for n in nodes if n["type"] == "clip_writer")
    heroes = [n for n in nodes if n["type"] == "hero"]
    ok(len(heroes) == 1 and heroes[0]["data"].get("actor") == MARINA_A and not heroes[0]["data"].get("photo"), "one hero - the actor; the photo left out")
    ok(into(edges, w["id"], "song") == [sn["id"]] and into(edges, w["id"], "cast") == [heroes[0]["id"]] and len(into(edges, w["id"], "idea")) == 1,
       "«Сценарист клипа» wired: song, idea, hero")
    st = graph.Ctx(gp, graph.load(gp["id"]))
    ok(graph.evaluate_node(st, sn["id"]).state == "ready", "the song node is ready (its piece known)")
    r = cl.post("/api/graphs/from-home", {**body, "actors": []})
    gp = projects.load(r.json()["project"])
    _, nodes, _ = gnodes(gp["id"])
    h = [n for n in nodes if n["type"] == "hero"]
    ok(len(h) == 1 and h[0]["data"].get("photo") and (projects.folder(gp["id"]) / h[0]["data"]["photo"]).exists(), "a photo alone: the hero from the photo")
    ok(cl.post("/api/graphs/from-home", {**body, "what": "beat"}).status_code == 400, "a beat clip: its own canvas, refused here")


def home_pairs() -> None:
    print("the home -> a canvas: what does not go together")
    r = cl.post("/api/graphs/from-home", {"what": "story_hero", "idea": "крыша", "actors": [MARINA_A], "photo": "hero.png"})
    ok(r.status_code == 400 and "первым кадром" in r.body.decode("utf-8") or "first frame" in r.body.decode("utf-8"), "a story hero's photo beside actors: said, as the autopilot says it")
    r = cl.post("/api/graphs/from-home", {"what": "story_start", "idea": "крыша", "actors": [MARINA_A], "photo": "hero.png"})
    ok(r.status_code == 200, "a story's first frame beside actors: fine")
    _, nodes, _ = gnodes(r.json()["project"])
    ok(any(n["type"] == "photo" and n["data"].get("file") for n in nodes) and [n["data"].get("actor") for n in nodes if n["type"] == "hero"] == [MARINA_A],
       "the first frame a Photo node, the actor the hero")
    wr = next(n["id"] for n in nodes if n["type"] == "writer")
    ok(any(n["type"] == "photo" and n["data"].get("start_for") == wr for n in nodes), "the first frame is marked for the writer: «Развернуть» wires it into scene 1")
    ok(cl.post("/api/graphs/from-home", {"what": "story", "idea": "x" * 10, "aspect": "5:4"}).status_code == 400, "an unknown frame: refused")


def every_lora() -> None:
    print("a «LoRA» for every scene: wired into the scenes a writer lays out")
    g = {"nodes": [{"id": "L", "type": "lora", "position": {"x": 0, "y": 0}, "data": {"items": [{"id": DOLLY, "strength": 0.5}], "every": True}},
                   {"id": "M", "type": "lora", "position": {"x": 0, "y": 0}, "data": {"items": []}},
                   {"id": "a", "type": "scene", "position": {"x": 0, "y": 0}, "data": {}}, {"id": "b", "type": "scene", "position": {"x": 0, "y": 0}, "data": {}}],
         "edges": []}
    graph.wire_every_lora(g, ["a", "b"])
    graph.wire_every_lora(g, ["a", "b"])
    ok(sorted((e["source"], e["target"]) for e in g["edges"]) == [("L", "a"), ("L", "b")], "every scene once; a LoRA without the mark is not wired")


video_to_graph()
home_story()
home_clip()
home_pairs()
every_lora()
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
