"""The LoRA of an actor's own pictures (app/actors.py pic_loras) without a GPU: the field is kept, cleaned and cleared like the
character `loras`; a PUT without it leaves it alone; the copy of the actor in a video (stamp) does not change with it; the
photo drawn from the look, the sheet and the tries hand them to the picture functions by model (Krea 2: the photo,
FLUX.2 Klein: the sheet, the tries and, when chosen, the photo); the Klein graph of the sheet carries them; the routes.

    .venv\\Scripts\\python.exe tools\\test_actor_pic_loras.py
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, actors_api, config, picture  # noqa: E402
from app.engine.comfy import EngineError  # noqa: E402
config.PIC_TEXT_MODEL = "krea2"   # not this machine's own choice («Настройки» → «Картинки по тексту»)
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_actor_pic_loras_"))
config.DATA_DIR = tmp   # the library goes into a temp folder, never into the studio's data/


def png(path: Path, size=(320, 200), color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


print("the field")
a = actors.save({"name": "Лира", "look_en": "a woman of about 30 with short red hair"})
ok("pic_loras" not in a, "a new actor has none")
PICKS = {"flux2": [{"id": "rebel", "name": "RebelReal", "strength": 0.8}, {"id": "rebel", "strength": 1.0}, {"id": "", "strength": 1}, "junk"],
         "krea": [{"id": "k1", "name": "K", "strength": 9}], "h3": [{"id": "video-one", "strength": 1}]}
a = actors.save({"id": a["id"], "pic_loras": PICKS})
ok(a["pic_loras"]["flux2"] == [{"id": "rebel", "name": "RebelReal", "strength": 0.8}], "kept per model, a LoRA once, an empty id and junk dropped")
ok(a["pic_loras"]["krea"][0]["strength"] == 5.0 and set(a["pic_loras"]) == {"flux2", "krea"}, "strength on the catalogue's scale; a video family is not a picture one")
ok(actors.get(a["id"])["pic_loras"] == a["pic_loras"], "it is on disk")
a2 = actors.save({"id": a["id"], "name": "Лира 2"})
ok(a2["pic_loras"] == a["pic_loras"], "a save without the field leaves it alone")
r = actors_api.actor_update(a["id"], actors_api.ActorBody(name="Лира 3", look_en="x"))
ok(r["pic_loras"] == a["pic_loras"] and r["name"] == "Лира 3", "PUT without pic_loras (the form of an older page) leaves it alone")
r = actors_api.actor_update(a["id"], actors_api.ActorBody(name="Лира 3", pic_loras={"flux2": [{"id": "consist", "strength": 0.5}]}))
ok(list(r["pic_loras"]) == ["flux2"] and r["pic_loras"]["flux2"][0]["id"] == "consist", "PUT with it replaces the whole set")
r = actors_api.actor_update(a["id"], actors_api.ActorBody(name="Лира 3", pic_loras={}))
ok("pic_loras" not in r and "pic_loras" not in actors.get(a["id"]), "an empty set clears it")
ok(actors.pic_loras(actors.get(a["id"]), "flux2") == [], "pic_loras() of an actor without any is empty")
actors.save({"id": a["id"], "pic_loras": PICKS})
ok(actors.pic_loras(actors.get(a["id"]), "flux2") == [{"id": "rebel", "strength": 0.8}], "pic_loras(): what picture.edit takes")

print("the video's copy of the actor")
png(actors.folder(a["id"]) / "photo.png")
actors.save({"id": a["id"], "pic_loras": {}})
st0 = actors.stamp(a["id"])
actors.save({"id": a["id"], "pic_loras": PICKS})
ok(actors.stamp(a["id"]) == st0, "stamp: the picture LoRA do not change it (a copy takes the look and the pictures, not how they were drawn)")
m = actors.member_data(a["id"])[0]
ok("pic_loras" not in m and m["actor_v"] == st0, "the cast member has no pic_loras")
actors.save({"id": a["id"], "loras": [{"model": "h3", "id": "face-lora", "strength": 1}]})
ok(actors.stamp(a["id"]) != st0 and actors.get(a["id"])["pic_loras"], "the character LoRA still change the stamp, and are kept apart")

print("what the drawing jobs hand to the pictures")
calls = []


async def fake_edit(job, prompt, refs, seed, w, h, dest, loras=(), pick=None):
    calls.append(("edit", [Path(r).name for r in refs], list(loras), (w, h)))
    png(dest, (w, h))


async def fake_generate(job, prompt, seed, w, h, dest, loras=(), pick=None):
    calls.append(("generate", [], list(loras), (w, h)))
    png(dest, (w, h))


picture.edit, picture.generate = fake_edit, fake_generate
job = SimpleNamespace(progress={})
RE, KR = [{"id": "rebel", "strength": 0.8}], [{"id": "k1", "strength": 5.0}]
asyncio.run(actors.draw_sheet(job, a["id"], seed=3))
ok([c[0] for c in calls] == ["edit", "edit"] and all(c[2] == RE for c in calls), "the sheet: both panels with the FLUX.2 LoRA")
calls.clear()
asyncio.run(actors.tries(job, a["id"], ["anime"], 1, frame="both"))
ok(len(calls) == 2 and all(c[0] == "edit" and c[2] == RE for c in calls), "the tries (face and body): the FLUX.2 LoRA")
calls.clear()
bare = actors.save({"name": "Без фото", "look_en": "a tall man", "pic_loras": PICKS})
asyncio.run(actors.draw_sheet(job, bare["id"], seed=3))
ok([c[0] for c in calls] == ["generate", "edit", "edit"] and calls[0][2] == KR and calls[1][2] == RE, "a sheet with no photo: Krea's LoRA on the figure, Klein's on the panels")
none = actors.save({"name": "Ничего", "look_en": "a tall man"})
calls.clear()
asyncio.run(actors.draw_sheet(job, none["id"], seed=3))
ok(all(c[2] == [] for c in calls), "an actor without any: no LoRA, as before")

print("the photo from the look")
mk = actors.save({"name": "По словам", "look_en": "an old fisherman", "outfit_en": "a yellow raincoat", "pic_loras": PICKS})
png(actors.folder(mk["id"]) / "face.png"); png(actors.folder(mk["id"]) / "turn.png"); png(actors.folder(mk["id"]) / "ref.png")
calls.clear()
res = asyncio.run(actors.draw_photo(job, mk["id"], "krea"))
ok(calls == [("generate", [], KR, actors.SOURCE_SIZE["person"])], "Krea 2: picture.generate with the Krea LoRA, full length")
ok(set(res["images"]) == {"photo"} and res["photo_drawn"] is True, "the new photo is the only picture (the old face, ref and turn are gone), photo_drawn")
calls.clear()
res = asyncio.run(actors.draw_photo(job, mk["id"], "flux2"))
ok(calls == [("edit", [], RE, actors.SOURCE_SIZE["person"])], "FLUX.2 Klein: picture.edit with no reference and the FLUX.2 LoRA")
models: list = []
real_edit = picture.edit


async def edit_model(*a):   # which FLUX is asked for, whatever «Настройки» say
    models.append((a[8] if len(a) > 8 else None, a[7]))
    return await real_edit(*a[:8])
picture.edit = edit_model
for config.PIC_TEXT_MODEL, config.PIC_REF_MODEL in (("krea2", "flux2"), ("flux3", "flux3"), ("flux2", "flux2")):
    models.clear()
    for m in ("flux2", "flux3"):
        asyncio.run(actors.draw_photo(job, mk["id"], m))
    ok(models == [("flux2", RE), ("flux3", [])], f"«Настройки» {config.PIC_TEXT_MODEL} / {config.PIC_REF_MODEL}: FLUX.2 and FLUX.3 each draw as themselves, FLUX.3 without LoRA")
picture.edit = real_edit
from app import models_page  # noqa: E402
has = models_page.has_file
config.PIC_TEXT_MODEL = "flux3"
models_page.has_file = lambda k: not k.startswith("FLUX3")
ok(actors.photo_problem("flux2") is None and config.FLUX3_UNET in actors.photo_problem("flux3"), "FLUX.3's files missing: FLUX.2 is still offered")
models_page.has_file = lambda k: not k.startswith("FLUX2")
ok(actors.photo_problem("flux3") is None and config.FLUX2_UNET in actors.photo_problem("flux2"), "... and the other way round")
models_page.has_file, config.PIC_TEXT_MODEL, config.PIC_REF_MODEL = has, "krea2", "flux2"
calls.clear()
asyncio.run(actors.draw_photo(job, mk["id"], "zzz"))
ok(calls[0][0] == "generate", "an unknown model means Krea 2")
ok(not list(actors.folder(mk["id"]).glob("*.tmp.png")), "no temp pictures left")
empty = actors.save({"name": "Пусто"})
try:
    asyncio.run(actors.draw_photo(job, empty["id"], "krea"))
    ok(False, "no look: refused")
except EngineError:
    ok(True, "no look: refused")

print("the sheet's Klein graph")
g = actors.sheet_graphs(actors.get(a["id"]), "ref.png", 1, loras=[("flux2/RebelReal.safetensors", 0.8)])
ok(all(n["lora0"]["class_type"] == "LoraLoaderModelOnly" and n["lora0"]["inputs"]["lora_name"] == "flux2/RebelReal.safetensors"
       and n["lora0"]["inputs"]["strength_model"] == 0.8 and n["fguider"]["inputs"]["model"] == ["lora0", 0] for n in g.values()), "both panels' graphs carry the LoRA")
g0 = actors.sheet_graphs(actors.get(a["id"]), "ref.png", 1)
ok(all("lora0" not in n and n["fguider"]["inputs"]["model"] == ["funet", 0] for n in g0.values()), "without LoRA the graph is the old one")

from app.engine import other_graphs  # noqa: E402
gp = other_graphs.flux2_edit("a portrait", [], 832, 1216, 1, "x", config.FLUX2_UNET, config.FLUX2_CLIP, config.FLUX2_VAE, [("l.safetensors", 0.7)])
ok(not any(k.startswith("fimg") for k in gp) and gp["fguider"]["inputs"]["positive"] == ["fpos", 0] and gp["fguider"]["inputs"]["model"] == ["lora0", 0],
   "a FLUX.2 photo from words: the same graph with no reference picture, the LoRA on the model")

print("the routes")
paths = main.app.openapi()["paths"]
ok("post" in paths.get("/api/actors/{aid}/draw-photo", {}) and "get" in paths.get("/api/actors/draw-models", {}), "POST draw-photo, GET draw-models")
dm = actors_api.actor_draw_models()
ok(set(dm) == {"krea", "moss", "flux2", "flux3"}, "draw-models says each model: None (ready) or why not")


def status(fn, *args, **kw):
    try:
        fn(*args, **kw)
        return 200
    except Exception as e:  # HTTPException
        return getattr(e, "status_code", 500)


ok(status(actors_api.actor_draw_photo, "nope") == 404, "draw-photo of an unknown actor: 404")
ok(status(actors_api.actor_draw_photo, empty["id"], actors_api.PhotoBody()) == 400, "draw-photo with no look: 400")
ru_only = actors.save({"name": "Русский", "look_ru": "старый рыбак"})
ok(status(actors_api.actor_draw_photo, ru_only["id"], actors_api.PhotoBody()) == 400, "draw-photo with the look only in Russian: 400 (translate it first)")

print("failed:", failed)
sys.exit(1 if failed else 0)
