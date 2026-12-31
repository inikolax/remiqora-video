r"""An actor's look as a scene's cast without the photo session's words (app/actors.py scene_look) without a GPU or an
LLM - GPU test 2026-12-11: Нина's «a professional fashion model, ..., a high-end fashion editorial photo, flattering studio
light» went into every scene and frame prompt. At use (a «Герой» node with the actor, a video's cast member) the pieces
about the picture go, the face, hair, body and clothes stay; the actor's file keeps its words; the describer is told not
to write them.

    .venv\Scripts\python.exe tools\test_actor_scene_look.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import actors, config  # noqa: E402
from app.llm import describe  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


NINA = ("a woman of about 25, olive skin, long dark wavy hair, green eyes, tall, a professional fashion model, adult, "
         "confident gaze, a high-end fashion editorial photo, flattering studio light")
MONSTER = ("a forest monster: a deer skull for a head with huge antlers, long black claws, nearly three metres tall, "
           "horror film still, dim cold light, deep shadows, unsettling, photorealistic")
STUDIO = ("studio", "backdrop", "background", "softbox", "editorial", "photo", "light", "film still", "photorealistic", "fashion model")


def words() -> None:
    print("scene_look")
    t = actors.scene_look(NINA)
    ok(t == "a woman of about 25, olive skin, long dark wavy hair, green eyes, tall, adult, confident gaze", f"Нина: the person only ({t!r})")
    ok(not any(w in t.lower() for w in STUDIO), "no studio, photo or light words left")
    t = actors.scene_look(MONSTER)
    ok("antlers" in t and "claws" in t and "film still" not in t and "cold light" not in t and "photorealistic" not in t,
       f"a monster: the body stays, the film still's light goes ({t!r})")
    ok(actors.scene_look("a portrait photo of a woman of 30 with red hair, freckles") == "a woman of 30 with red hair, freckles",
       "«a portrait photo of» cut, the woman kept")
    ok(actors.scene_look("a man standing against a grey studio backdrop, short hair") == "a man standing, short hair", "«against a studio backdrop» cut")
    ok(actors.scene_look("light blue eyes, light stubble, a round orange-lit chest core") == "light blue eyes, light stubble, a round orange-lit chest core",
       "«light» of the eyes, the stubble and «orange-lit» are the person's")
    ok(actors.scene_look("a fitted black cocktail dress, gold earrings, black heels") == "a fitted black cocktail dress, gold earrings, black heels",
       "an outfit without such words: as it is")
    ok(actors.scene_look("модель лет 25, смуглая, длинные тёмные волосы, студийный свет, на сером фоне") == "модель лет 25, смуглая, длинные тёмные волосы",
       "Russian: «студийный свет», «на сером фоне» go")
    ok(actors.scene_look("") == "" and actors.scene_look("soft studio light") == "soft studio light", "empty, or nothing but the photo: as it is")


def at_use() -> None:
    print("at use: the hero node and the cast member; the file untouched")
    tmp = Path(tempfile.mkdtemp(prefix="test_actor_scene_look_"))
    config.DATA_DIR = tmp
    try:
        a = actors.save({"name": "Нина", "look_en": NINA, "look_ru": "модель лет 25, высокая, студийный свет",
                         "outfit_en": "a fitted black cocktail dress, black heels", "kind": "person"})
        Image.new("RGB", (64, 96), (120, 60, 60)).save(actors.image_path(a["id"], "photo"))
        d = actors.hero_data({"actor": a["id"]})
        ok(d["en"] == actors.scene_look(NINA) and "studio" not in d["en"] and d["outfit_en"].endswith("black heels"),
           "the «Герой» node: the look without the studio, the outfit as written")
        ok(d["ru"] == "модель лет 25, высокая", "... the Russian look too")
        c, _, _ = actors.member_data(a["id"])
        ok(c["en"] == d["en"] and c["ru"] == d["ru"], "a video's cast member: the same")
        saved = json.loads((actors.folder(a["id"]) / "actor.json").read_text(encoding="utf-8"))
        ok(saved["look_en"] == NINA and actors.get(a["id"])["look_en"] == NINA, "the actor's file keeps its words")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def describer() -> None:
    print("the describer's request")
    for k in ("person", "animal"):
        s = describe.system_for(k)
        ok("studio" in s and "backdrop" in s and "photo" in s, f"{k}: told not to write the picture's studio, backdrop, photo")
    ok("fashion model" in describe.SYSTEM, "a person: no «fashion model» profession")


if __name__ == "__main__":
    words()
    at_use()
    describer()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
