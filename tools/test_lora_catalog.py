"""The LoRA catalogue (the creation flow's stage 4, app/lora_catalog.py) without a GPU: tiny fake .safetensors headers in
temp LoRA folders - what the catalogue lists (parsed or «не разобрана», the model by the folder, the trigger read from
the file: metadata, ss_tag_frequency), a record saved, forgotten; the trigger inserted into the prompt the engine gets
only for a catalogued LoRA with the flag (a LoRA without a record shoots with the very same key and prompt as before);
a look's style LoRA and an actor's character LoRA coming into the video when its model matches and not when it does
not; «LoRA в этом ролике» with the origins; a scene's own additions; the pictures' LoRA.

    .venv\\Scripts\\python.exe tools\\test_lora_catalog.py
"""
from __future__ import annotations

import asyncio
import json
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, config, jobs, krea_loras, lora_catalog, lora_prefs, looks, loras, picture, projects, render  # noqa: E402
from app.planner import check  # noqa: E402
config.PIC_TEXT_MODEL = "krea2"   # not this machine's own choice («Настройки» → «Картинки по тексту»)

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


tmp = Path(tempfile.mkdtemp(prefix="test_lora_catalog_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
looks.MY_FILE = tmp / "my_looks.json"
for k, sub in (("LORA_DIRS", "h3"), ("LTX23_LORA_DIRS", "ltx23"), ("LTX25_LORA_DIRS", "ltx25"), ("WAN_LORA_DIRS", "wan5b"),
               ("KREA_LORA_DIRS", "krea"), ("MOSS_LORA_DIRS", "moss"), ("FLUX2_LORA_DIRS", "flux2")):
    setattr(config, k, [tmp / "loras" / sub])
for lib in loras.LIBRARIES.values():
    lib._cache.clear()
krea_loras.LIBRARY._cache.clear()
cl = AsgiClient(main.app)


def fake(path: Path, keys: dict, meta: dict | None = None) -> Path:
    """A .safetensors with only a header (shapes, no weights read by the catalogue)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    head = {k: {"dtype": "BF16", "shape": shape, "data_offsets": [0, 0]} for k, shape in keys.items()}
    if meta:
        head["__metadata__"] = meta
    raw = json.dumps(head).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw)
    return path


H3_KEYS = {"diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight": [16, 5376], "diffusion_model.blocks.0.attn.qkv_proj.lora_B.weight": [16000, 16]}
LTX_KEYS = {"diffusion_model.transformer_blocks.0.attn1.to_q.lora_A.weight": [16, 4096], "diffusion_model.transformer_blocks.0.attn1.to_q.lora_B.weight": [4096, 16]}
KREA_KEYS = {"blocks.0.attn.wq.lora_A.weight": [16, 6144], "blocks.0.attn.wq.lora_B.weight": [6144, 16]}
FLUX_KEYS = {"double_blocks.0.img_attn.qkv.lora_A.weight": [16, 3072], "double_blocks.0.img_attn.qkv.lora_B.weight": [9216, 16]}

fake(tmp / "loras/h3/style/portra.safetensors", H3_KEYS, {"modelspec.trigger_phrase": "portra film,"})
fake(tmp / "loras/h3/marina_v2.safetensors", H3_KEYS, {"ss_tag_frequency": json.dumps({"10_mar1na": {"mar1na woman": 12, "smile": 3}})})
fake(tmp / "loras/h3/slow_dolly.safetensors", H3_KEYS)
fake(tmp / "loras/ltx23/my_lora_final_v3.safetensors", LTX_KEYS)
fake(tmp / "loras/ltx25/lineart.safetensors", LTX_KEYS, {"trigger_word": "lineart anime"})
fake(tmp / "loras/krea/klein_paint.safetensors", KREA_KEYS, {"ss_trigger_word": "painted portrait"})
fake(tmp / "loras/flux2/klein_style.safetensors", FLUX_KEYS)
fake(tmp / "loras/h3/full_weights.safetensors", {"blocks.0.attn.qkv_proj.weight": [5376, 5376]})   # not a LoRA: left out

PORTRA, MARINA, DOLLY = "d0/style/portra.safetensors", "d0/marina_v2.safetensors", "d0/slow_dolly.safetensors"
MYLORA, LINEART = "ltx23:d0/my_lora_final_v3.safetensors", "ltx25:d0/lineart.safetensors"
KREA, FLUX = "d0/klein_paint.safetensors", "flux2:d0/klein_style.safetensors"


def cat() -> dict:
    return {(e["model"], e["id"]): e for e in cl.get("/api/lora-catalog").json()["loras"]}


def listing() -> None:
    print("the catalogue lists the files of the folders")
    c = cat()
    ok(len(c) == 7 and ("h3", "d0/full_weights.safetensors") not in c, f"7 LoRA, full weights left out ({sorted(c)})")
    e = c[("h3", PORTRA)]
    ok(not e["parsed"] and e["model"] == "h3" and e["model_name"] == "MiniMax H3" and e["trigger"] == "portra film,"
       and e["insert_trigger"] is False and e["insert_default"] is True, "unparsed: the model by the folder, the trigger from the metadata, nothing inserted yet")
    ok(c[("h3", MARINA)]["trigger_file"] == "mar1na woman", "a trigger from ss_tag_frequency (its most frequent short tag)")
    ok(c[("ltx23", MYLORA)]["trigger"] == "" and c[("ltx23", MYLORA)]["insert_default"] is False and c[("ltx23", MYLORA)]["name"] == "My lora final v3",
       "no trigger in the file: empty, the name from the file")
    ok(c[("krea", KREA)]["kind"] == "picture" and c[("krea", KREA)]["trigger"] == "painted portrait", "Krea 2's LoRA: a picture LoRA with its trigger")
    ok(c[("ltx25", LINEART)]["model"] == "ltx25", "LTX 2.5's folder: LTX 2.5")


def records() -> None:
    print("a record: name, type, trigger, insert, strength")
    r = cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": PORTRA, "name": "Kodak Portra film", "type": "style",
                                                 "trigger": "portra film", "insert_trigger": True, "strength": 0.9})
    e = r.json()
    ok(r.status_code == 200 and e["parsed"] and e["type"] == "style" and e["insert_trigger"] and e["strength"] == 0.9, f"saved ({r.status_code})")
    ok(lora_prefs.strength(PORTRA, "h3") == 0.9, "the strength is lora_prefs' (the model card's «LoRA» tab: one value)")
    ok(cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": PORTRA, "type": "nope"}).status_code == 400, "an unknown type is refused")
    ok(cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": "d0/none.safetensors", "type": "style"}).status_code == 404, "a file not in the folders: 404")
    ok(cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": PORTRA, "type": "style", "strength": 7}).status_code == 422, "a strength off the one scale (-5..5) is refused")
    cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": DOLLY, "name": "Slow dolly", "type": "motion", "trigger": "slow dolly in", "insert_trigger": False})
    ok(cat()[("h3", DOLLY)]["parsed"] and not cat()[("h3", DOLLY)]["insert_trigger"], "«я вставлю сам»: a record that inserts nothing")
    files = sorted(p.name for p in (tmp / "loras").rglob("*.safetensors"))
    ok(len(files) == 8, "the files themselves untouched")


def triggers() -> None:
    print("trigger insertion")
    items = [{"id": PORTRA, "strength": 0.8}, {"id": DOLLY, "strength": 0.7}, {"id": MARINA, "strength": 1}]
    p = "The heroine walks along the shore."
    ok(lora_catalog.with_triggers(p, items, "h3") == "portra film. The heroine walks along the shore.",
       "only the catalogued LoRA with the flag: its trigger as the first sentence")
    ok(lora_catalog.with_triggers("Portra Film look. " + p, items, "h3") == "Portra Film look. " + p, "already in the prompt (any case): not again")
    once = lora_catalog.with_triggers(p, items, "h3")
    ok(lora_catalog.with_triggers(once, items, "h3") == once, "applied twice: once")
    ok(lora_catalog.with_triggers(p, [{"id": MARINA, "strength": 1}], "h3") == p, "a LoRA without a record: the very same prompt")
    vis = "[VISUAL]: A woman talks.\n[SPEECH]: Hi.\n[SOUNDS]: Voice."
    ok(lora_catalog.with_triggers(vis, items, "h3").startswith("[VISUAL]: portra film. A woman"), "ID-LoRA's parts: right after [VISUAL]")
    cl.request("PUT", "/api/lora-catalog", {"model": "krea", "id": KREA, "name": "Painted", "type": "style", "trigger": "painted portrait", "insert_trigger": True})
    ok(lora_catalog.with_triggers("A woman, close-up.", [{"id": KREA}], "krea") == "painted portrait. A woman, close-up.", "a picture model's trigger (Krea 2)")
    ok(lora_catalog.with_triggers("A woman.", [{"id": KREA}], "h3") == "A woman.", "Krea's d0/ id is not H3's d0/: the family keys the record")


def shoot_scene_keys() -> None:
    print("a shot: the same key without a record, the trigger in the engine's prompt with one")
    proj = projects.create({"aspect": "16:9", "quality": "draft", "video_model": "h3"})
    shots = projects.folder(proj["id"]) / "scenes"
    shots.mkdir(parents=True, exist_ok=True)
    prompt, items = "A man walks.", [{"id": MARINA, "strength": 1.0}]
    k0 = render.scene_key(prompt, 1, 960, 544, 121, items, None, [], "h3")
    for ext in ("mp4", "png"):
        (shots / f"{k0}.{ext}").write_bytes(b"x")
    got = asyncio.run(render.shoot_scene(None, proj["id"], shots, prompt, "new", 1, 960, 544, 121, items, None, [], "draft"))
    ok(got and got["cached"] and got["key"] == k0, "an uncatalogued LoRA: the shot made before is the same shot (its key)")
    cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": MARINA, "name": "Marina v2", "type": "character", "trigger": "mar1na woman", "insert_trigger": True})
    seen = {}

    async def fake_shoot(job, p, *a, **kw):
        seen["prompt"] = p
        raise RuntimeError("stop")
    real, jobs.shoot = jobs.shoot, fake_shoot
    try:
        asyncio.run(render.shoot_scene(None, proj["id"], shots, prompt, "new", 1, 960, 544, 121, items, None, [], "draft"))
    except RuntimeError:
        pass
    finally:
        jobs.shoot = real
    ok(seen.get("prompt") == "mar1na woman. A man walks.", f"catalogued with the flag: the engine gets the trigger ({seen.get('prompt')})")
    cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": MARINA, "name": "Marina v2", "type": "character", "trigger": "mar1na woman", "insert_trigger": False})
    got = asyncio.run(render.shoot_scene(None, proj["id"], shots, prompt, "new", 1, 960, 544, 121, items, None, [], "draft"))
    ok(got and got["cached"], "the flag off: the old shot again")
    cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": MARINA, "name": "Marina v2", "type": "character", "trigger": "mar1na woman", "insert_trigger": True})


def video(model="h3", look="", cast=None) -> dict:
    proj = projects.create({"aspect": "16:9", "quality": "draft", "video_model": model})
    plan = {"mode": "one", "seconds": 10, "style_en": "Cinematic.", "audio_en": "",
            "scenes": [{"index": 0, "id": "s0", "kind": "new", "beats_en": ["She walks."], "ru": "идёт", "seed": 1},
                       {"index": 1, "id": "s1", "kind": "new", "beats_en": ["She stops."], "ru": "стоит", "seed": 2}],
            "cast": cast or []}
    if look:
        looks.choose(plan, "cinema", look, "")
    proj["plan"] = check.plan(plan)
    return projects.save(proj)


def look_brings() -> None:
    print("a look carries its style LoRA")
    r = cl.post("/api/looks/mine", {"name": "Тёплая плёнка", "base": "live_cinema", "own": "мягкий контровой свет",
                                    "loras": [{"model": "h3", "id": PORTRA, "strength": 0.8}]})
    lid = r.json()["id"]
    ok(r.status_code == 200 and r.json()["loras"] == [{"model": "h3", "id": PORTRA, "strength": 0.8}], "«Новый вид» with its style LoRA")
    ok(cat()[("h3", PORTRA)]["attached"][0]["name"] == "Тёплая плёнка", "the catalogue: «прикреплена к виду „Тёплая плёнка“»")
    p = video("h3", lid)
    ok(p["plan"]["look_mine"].get("loras"), "the video's look snapshot keeps the LoRA")
    ok(lora_catalog.applied(p) == [{"id": PORTRA, "strength": 0.8}], "H3 video: the look's LoRA is applied")
    ok(render.loras_of(p["settings"], p["plan"]["scenes"][0], lora_catalog.applied(p)) == [{"id": PORTRA, "strength": 0.8}], "and a scene shoots with it")
    rows = cl.get(f"/api/projects/{p['id']}/loras").json()
    v = rows["video"][0]
    ok(v["origin"] == {"kind": "look", "name": "Тёплая плёнка"} and v["applies"] and v["name"] == "Kodak Portra film" and v["insert"],
       "«LoRA в этом ролике»: «из вида „Тёплая плёнка“», applied, its trigger inserted")
    q = video("ltx23", lid)
    ok(lora_loras(q, "ltx23") == [], "an LTX 2.3 video: the H3 LoRA is not applied")
    rq = cl.get(f"/api/projects/{q['id']}/loras").json()["video"][0]
    ok(not rq["applies"] and rq["foreign"], "and the row says it does not fit the model")
    p["settings"]["lora_off"] = [lora_catalog.key("h3", PORTRA)]
    ok(lora_catalog.applied(p) == [], "taken out of this video by hand (lora_off): not applied")
    p["settings"]["lora_off"] = []
    p["settings"]["loras"] = [{"id": PORTRA, "strength": 0.5}]
    ok(lora_catalog.applied(p) == [{"id": PORTRA, "strength": 0.5}], "its strength changed in the video: the hand's value wins, once")


def lora_loras(p: dict, fam: str) -> list:
    return [x for x in loras.for_model(lora_catalog.applied(p), fam)]


def actor_brings() -> None:
    print("an actor carries their character LoRA")
    a = actors.save({"name": "Марина", "look_en": "a woman with red hair", "kind": "person"})
    st0 = actors.stamp(a["id"])
    r = cl.request("PUT", f"/api/actors/{a['id']}/loras", {"loras": [{"model": "h3", "id": MARINA, "strength": 0.9}, {"model": "h3", "id": DOLLY}]})
    ok(r.status_code == 200 and r.json()["loras"] == [{"model": "h3", "id": MARINA, "strength": 0.9}], "«LoRA персонажа»: one per model family")
    ok(actors.stamp(a["id"]) != st0, "the actor's stamp changes: a video's copy offers «Обновить из Библиотеки»")
    b = actors.save({"name": "Артём", "look_en": "a man", "kind": "person"})
    ok(actors.stamp(b["id"]) == actors.stamp(b["id"]) and "loras" not in actors.get(b["id"]), "an actor without a LoRA keeps the stamp as it was")
    c, _, _ = actors.member_data(a["id"])
    ok(c.get("loras") == [{"model": "h3", "id": MARINA, "strength": 0.9}], "the cast copy takes the LoRA")
    p = video("h3", cast=[{**c, "photo": None}])
    ok({"id": MARINA, "strength": 0.9} in lora_catalog.applied(p), "H3 video with the actor: applied")
    rows = cl.get(f"/api/projects/{p['id']}/loras").json()["video"]
    ok(any(x["origin"].get("kind") == "actor" and x["origin"].get("name") == "Марина" for x in rows), "origin: «от актёра „Марина“»")
    q = video("ltx25", cast=[{**c, "photo": None}])
    ok(lora_loras(q, "ltx25") == [], "an LTX 2.5 video with the same actor: nothing applied")
    # attach through the catalogue: one target only
    r = cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": MARINA, "name": "Marina v2", "type": "character", "trigger": "mar1na woman",
                                                 "insert_trigger": True, "strength": 0.9, "attach": {"kind": "actor", "id": b["id"]}})
    ok(r.status_code == 200 and [x["id"] for x in r.json()["attached"]] == [b["id"]], "attached to another actor: taken off the first")
    ok("loras" not in actors.get(a["id"]), "the first actor has no LoRA now")
    bad = cl.request("PUT", "/api/lora-catalog", {"model": "h3", "id": DOLLY, "type": "motion", "attach": {"kind": "actor", "id": b["id"]}})
    ok(bad.status_code == 400, "a motion LoRA is not attached to an actor")


def scene_extra() -> None:
    print("a scene's own additions and an older scene's own set")
    p = video("h3")
    p["settings"]["loras"] = [{"id": DOLLY, "strength": 0.7}]
    s = dict(p["plan"]["scenes"][0], lora_extra=[{"id": MARINA, "strength": 1.1}])
    vl = lora_catalog.applied(p)
    ok(render.loras_of(p["settings"], s, vl) == [{"id": DOLLY, "strength": 0.7}, {"id": MARINA, "strength": 1.1}], "the video's plus the scene's own")
    old = dict(p["plan"]["scenes"][0], loras=[])
    ok(render.loras_of(p["settings"], old, vl) == [], "an older scene's own empty set: still none (as before)")
    ok(render.loras_of(p["settings"], p["plan"]["scenes"][1]) == [{"id": DOLLY, "strength": 0.7}], "no video list given: settings.loras, as before")
    plan = check.plan({**p["plan"], "scenes": [s, p["plan"]["scenes"][1]]})
    ok(plan["scenes"][0]["lora_extra"] == [{"id": MARINA, "strength": 1.1}], "check.plan keeps lora_extra")
    p["plan"] = plan
    p = projects.save(p)
    rows = cl.get(f"/api/projects/{p['id']}/loras").json()
    ok(rows["scenes"][0]["origin"] == {"kind": "scene", "n": 1} and rows["video"][0]["origin"] == {"kind": "manual"}, "origins: «только сцена 1», «добавлена вручную»")


def pictures() -> None:
    print("the pictures' LoRA")
    a = actors.save({"name": "Вера", "look_en": "a woman", "kind": "person", "loras": [{"model": "krea", "id": KREA, "strength": 0.6}]})
    c, _, _ = actors.member_data(a["id"])
    p = video("h3", cast=[{**c, "photo": None}])
    p["settings"]["pic_loras"] = {"flux2": [{"id": FLUX, "strength": 0.8}]}
    ok(picture.project_loras(p, "krea") == [{"id": KREA, "strength": 0.6}], "Krea portraits: the actor's picture LoRA")
    ok(picture.project_loras(p, "flux2") == [{"id": FLUX, "strength": 0.8}], "FLUX.2 frames: the hand's, as before")
    ok(picture.project_loras(p["settings"], "krea") == [], "given the settings only: exactly as before")
    ok(lora_catalog.applied(p) == [], "a picture LoRA never goes into the video model")


def forget() -> None:
    print("forgetting a record")
    cl.post("/api/lora-catalog/forget", {"model": "h3", "id": PORTRA})
    ok(not cat()[("h3", PORTRA)]["parsed"], "«не разобрана» again")
    ok(lora_catalog.with_triggers("A man.", [{"id": PORTRA}], "h3") == "A man.", "and inserts nothing")


listing()
records()
triggers()
shoot_scene_keys()
look_brings()
actor_brings()
scene_extra()
pictures()
forget()
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
