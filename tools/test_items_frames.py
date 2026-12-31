"""The video's Library items in the start frames (app/items.py, app/frames.py) without a GPU: the clothes worn by the
first hero (the outfit dressed, the frame's references and words by role and ordinal), the props given to the frames
whose scenes name them, FLUX.2 Klein's limit (people, then the place, then the items; the rest left out and said in the
job's notes), an empty frame with a prop, the writer's brief lines, and a plan without items drawn exactly as before.

    .venv\\Scripts\\python.exe tools\\test_items_frames.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the modules as the server loads them
from app import config, frames, items, jobs, picture, projects  # noqa: E402
from app.llm import writer  # noqa: E402
from app.planner import prompts  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)
        self.saved.clear()


tmp = Path(tempfile.mkdtemp(prefix="test_items_frames_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()


def png(path: Path, color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color).save(path)
    return path


def make_item(name: str, kind: str, desc: str) -> str:
    a = items.save({"name": name, "kind": kind, "desc_en": desc})
    items.put_image(a["id"], png(tmp / "src" / f"{a['id']}.png"))
    return a["id"]


JACKET = make_item("Красная куртка", "jacket", "A red leather jacket with a wide collar.")
HAT = make_item("Шляпа", "hat", "a black felt fedora")
GUITAR = make_item("Гитара", "prop", "a red electric guitar with a white pickguard")
CUP = make_item("Чашка", "prop", "a white ceramic cup of coffee")
BOOTS = make_item("Сапоги", "shoes", "a pair of black leather boots")


def make_project(with_items: list[str], place: bool = False) -> dict:
    proj = projects.create({"aspect": "16:9", "video_model": "h3", "quality": "draft"})
    folder = projects.folder(proj["id"])
    png(folder / "hero.png", (200, 150, 120))
    plan = writer.new_plan("Девушка играет на гитаре в кафе", 15, "one", seed=1)
    plan.update(style_en="live-action cinematic film, natural light.", title_ru="Тест")
    plan["cast"] = [{"gender": "female", "age": 25, "en": "a 25-year-old woman with long dark hair", "outfit_en": "a grey hoodie and blue jeans",
                     "ru": "девушка", "outfit_ru": "серая толстовка", "photo": "hero.png"}]
    texts = [("Она берёт гитару и садится у окна.", "She picks up the guitar and sits by the window."),
             ("Она смотрит в окно.", "She looks out of the window at the rain."),
             ("Она пьёт из чашки и играет на гитаре.", "She sips from the cup and strums the guitars.")]
    for s, (ru, en) in zip(plan["scenes"], texts):
        s.update(kind="new", ru=ru, beats_en=[en], place_en="A small cafe at night.", framing="medium", who=[1])
    if place:
        png(folder / "place_1.png", (30, 30, 90))
        plan["places"] = [{"id": "p1", "name_ru": "Кафе", "en": "a small cafe with wooden tables", "photo": "place_1.png"}]
        for s in plan["scenes"]:
            s["place"] = "p1"
    if with_items:
        plan["items"] = items.items_for(with_items, folder)
        items.dress(plan)
    from app.planner import check
    proj["plan"] = check.plan(plan)
    return projects.save(proj)


def stubs(pt: Patch, seen: list, crop: bool = False) -> None:
    async def edit(job, prompt, refs, seed, w, h, dest, loras=None):
        seen.append({"prompt": prompt, "refs": [Path(r).name for r in refs]})
        png(Path(dest))

    async def generate(job, prompt, seed, w, h, dest, loras=None):
        seen.append({"prompt": prompt, "refs": None})
        png(Path(dest))
    pt(picture, "edit", edit)
    pt(picture, "generate", generate)
    pt(frames, "similarity", lambda a, b: 0.9)
    pt(frames.render, "picture_size", lambda st, card: (1024, 576))
    pt(frames.render, "scene_card", lambda plan, st, s: None)
    face = tmp / "face_crop.png"
    png(face)
    pt(frames, "face_crop", (lambda p: face) if crop else (lambda p: None))


def job() -> jobs.Job:
    j = jobs.Job(id="t-frames", params={}, kind="frames", status="running", steps=0)
    return j


def helpers() -> None:
    print("the helpers")
    ok(items.head({"desc_en": "a red electric guitar with a white pickguard"}) == "guitar", "head: the noun before the details")
    ok(items.head({"desc_en": "a pair of black leather boots"}) == "boots", "head: «a pair of ...» -> the thing")
    ok(items.head({"desc_en": "a white ceramic cup of coffee"}) == "cup", "head: «a cup of coffee» -> cup")
    g = {"name": "Гитара", "desc_en": "a red electric guitar"}
    ok(items.mentions(g, {"ru": "Она берёт гитару", "beats_en": []}), "the Russian name in another ending")
    ok(items.mentions(g, {"ru": "", "beats_en": ["Two GUITARS hang on the wall."]}), "the English word, a plural, any case")
    ok(not items.mentions(g, {"ru": "", "beats_en": ["The guitarist sings."]}), "a longer English word is not the guitar")
    ok(not items.mentions(g, {"ru": "Она поёт", "beats_en": ["She sings by the window."]}), "not named: no")
    ok(items.label({"name": "Fender", "desc_en": "a red guitar"}) == "fender" and items.label(g) == "guitar", "label: a Latin name, else the English word")
    plan = {"mode": "one", "cast": [{"outfit_en": "a grey hoodie", "outfit_ru": "толстовка"}],
            "items": [items.plan_item(items.get(JACKET)), items.plan_item(items.get(GUITAR))]}
    items.dress(plan)
    c = plan["cast"][0]
    ok(c["outfit_en"] == "a grey hoodie, a red leather jacket with a wide collar" and c["outfit_ru"] == "толстовка, Красная куртка",
       f"dress: the clothes added to the first hero's outfit ({c['outfit_en']!r})")
    items.dress(plan)
    ok(c["outfit_en"] == "a grey hoodie, a red leather jacket with a wide collar", "dress: once")
    c["outfit_en"] = "a blue dress"   # rewritten (a look's rules): dressed again
    items.dress(plan)
    ok(c["outfit_en"] == "a blue dress, a red leather jacket with a wide collar", "dress: again after a rewrite")
    # an actor's own dress and a dress item: one dress, not two (GPU test 2026-12-11, Нина + «Платье в горошек»)
    polka = {"id": "item-x", "group": "clothes", "kind": "dress", "name": "Платье в горошек", "desc_en": "a red dress with white polka dots"}
    beanie = {"id": "item-y", "group": "clothes", "kind": "hat", "name": "Шапка", "desc_en": "a red knitted beanie"}
    nina = {"mode": "one", "items": [beanie, polka], "cast": [{"outfit_en": "a fitted black cocktail dress, gold earrings, black heels",
                                                              "outfit_ru": "чёрное коктейльное платье, золотые серьги, чёрные туфли"}]}
    items.dress(nina)
    c = nina["cast"][0]
    ok(c["outfit_en"] == "gold earrings, black heels, a red knitted beanie, a red dress with white polka dots",
       f"dress: the item's dress takes the place of the hero's own ({c['outfit_en']!r})")
    ok(c["outfit_ru"] == "золотые серьги, чёрные туфли, Шапка, Платье в горошек", f"dress: the Russian outfit too ({c['outfit_ru']!r})")
    items.dress(nina)
    ok(c["outfit_en"] == "gold earrings, black heels, a red knitted beanie, a red dress with white polka dots", "dress: once, the item's own dress stays")
    suit = {"mode": "one", "items": [{"id": "s", "group": "clothes", "kind": "top", "name": "Рубашка", "desc_en": "a plaid flannel shirt"}],
            "cast": [{"outfit_en": "a white blouse, blue jeans, sneakers", "outfit_ru": ""}]}
    items.dress(suit)
    ok(suit["cast"][0]["outfit_en"] == "blue jeans, sneakers, a plaid flannel shirt", f"dress: a top replaces the top only ({suit['cast'][0]['outfit_en']!r})")
    bare = {"mode": "one", "cast": [{"outfit_en": "a grey hoodie"}]}
    items.dress(bare)
    ok(bare["cast"][0] == {"outfit_en": "a grey hoodie"}, "dress: no items - nothing changes")
    lines = items.writer_lines(plan)
    ok("Character 1 wears these clothes" in lines and "red leather jacket" in lines and "«Гитара» - a red electric guitar" in lines
       and "«guitar»" in lines, "the writer's lines: the clothes on character 1, the props with their words")
    ok(items.writer_lines({"mode": "one"}) == "" and "Character 1" not in items.writer_lines({**plan, "mode": "none"}), "no items: no lines; no people: no clothes line")
    p0 = writer.new_plan("x", 10, "one", seed=1)
    ok("objects" not in writer._brief(p0) and "clothes" not in writer._brief(p0), "an older plan's brief has no items' words")
    p1 = json.loads(json.dumps(p0))
    p1["items"] = plan["items"]
    ok(writer._brief(p1) == writer._brief(p0) + items.writer_lines(p1), "a plan with items: the brief plus the lines")


def frames_one() -> None:
    print("the frames: clothes on the first hero, props where named")
    pt = Patch()
    seen: list = []
    stubs(pt, seen)
    try:
        # a plan without items: the same references and words as before (prompt_of without the new arguments)
        old = make_project([])
        r = asyncio.run(frames.draw_one(job(), old, 0, 5))
        s0 = old["plan"]["scenes"][0]
        names = [prompts.speaker(old["plan"], 1)]
        want = frames.prompt_of(old["plan"], s0, names, False, False, ["a grey hoodie and blue jeans"], "medium")
        ok(seen[-1]["refs"] == ["hero.png"] and seen[-1]["prompt"] == want, "no items: the hero's photo and the old prompt word for word")
        ok("items" not in r["update"]["frame"] and "items_left" not in r, "no items: nothing about them in the frame")

        proj = make_project([JACKET, GUITAR])
        folder = projects.folder(proj["id"])
        ok((folder / f"{JACKET}.png").exists() and (folder / f"{GUITAR}.png").exists(), "the items' photos copied into the project as <id>.png")
        ok([x["group"] for x in proj["plan"]["items"]] == ["clothes", "props"] and proj["plan"]["items"][0]["photo"] == f"{JACKET}.png",
           "plan[\"items\"]: id, group, photo")
        ok("red leather jacket" in proj["plan"]["cast"][0]["outfit_en"], "the hero's outfit carries the jacket")
        r = asyncio.run(frames.draw_one(job(), proj, 0, 5))
        got = seen[-1]
        ok(got["refs"] == ["hero.png", f"{JACKET}.png", f"{GUITAR}.png"], f"scene 1 names the guitar: people, then the jacket, then the guitar ({got['refs']})")
        ok("The heroine wears the jacket or coat from the second image, worn over the top." in got["prompt"], "the jacket by its role and ordinal")
        ok("The guitar from the third image is in the picture: exactly the same object, held or placed as the scene says." in got["prompt"],
           "the guitar by its word and ordinal")
        ok("exactly the same face and hair; the clothes as written below, not as in the image" in got["prompt"],
           "the hero keeps the face, the clothes as written (not the photo's)")
        ok(r["update"]["frame"].get("items") == [JACKET, GUITAR], "the frame records the items it was drawn with")
        asyncio.run(frames.draw_one(job(), proj, 1, 5))
        # the guitar is not put down anywhere: the hero's own, in every frame of theirs (items.unplaced, GPU test 2026-12-11)
        ok(seen[-1]["refs"] == ["hero.png", f"{JACKET}.png", f"{GUITAR}.png"] and "guitar" in seen[-1]["prompt"].lower(),
           "scene 2 does not name the guitar: the hero still has it")
    finally:
        pt.undo()


def frames_limit() -> None:
    print("FLUX.2 Klein's limit: people, the place, then the items")
    pt = Patch()
    seen: list = []
    stubs(pt, seen, crop=True)
    try:
        proj = make_project([JACKET, HAT, GUITAR, CUP], place=True)
        j = job()
        r = asyncio.run(frames.draw_one(j, proj, 2, 5))   # scene 3 names the cup and the guitar
        got = seen[-1]
        ok(got["refs"] == ["face_crop.png", "hero.png", "place_1.png", f"{JACKET}.png", f"{HAT}.png"] and len(got["refs"]) == config.FLUX2_MAX_REFS,
           f"the face, the photo, the place, then two items ({got['refs']})")
        ok("The location is the place in the third image" in got["prompt"] and "the jacket or coat from the fourth image" in got["prompt"]
           and "the headwear from the fifth image, worn on the head" in got["prompt"], "the ordinals follow the references")
        ok("The heroine wears the jacket or coat from the fourth image, worn over the top; and the headwear from the fifth image, worn on the head" in got["prompt"],
           "two clothes in one sentence")
        notes = j.progress.get("notes") or []
        ok(r.get("items_left") == ["Гитара", "Чашка"] and r["update"]["frame"].get("items_left") == ["Гитара", "Чашка"]
           and notes and "«Гитара», «Чашка»" in notes[0] and "Сцена 3" in notes[0], f"the rest left out and said ({notes})")
    finally:
        pt.undo()


def frames_empty() -> None:
    print("a frame without people: the prop it names")
    pt = Patch()
    seen: list = []
    stubs(pt, seen)
    try:
        proj = make_project([JACKET, CUP])
        s = proj["plan"]["scenes"][2]
        s["frame_people"] = []   # nobody in the frame (an insert)
        projects.save(proj)
        r = asyncio.run(frames.draw_one(job(), proj, 2, 5))
        got = seen[-1]
        ok(got["refs"] == [f"{CUP}.png"], f"no place picture: FLUX.2 Klein with the cup only ({got['refs']})")
        ok("The cup from the first image is in the picture: exactly the same object, placed as the scene says." in got["prompt"]
           and "There are no people" in got["prompt"] and "jacket" not in got["prompt"], "the cup placed, nobody, no jacket")
        ok(r["update"]["frame"].get("empty") and r["update"]["frame"].get("items") == [CUP], "an empty frame with the cup")
        s["ru"], s["beats_en"] = "Дождь за окном.", ["Rain runs down the window."]
        projects.save(proj)
        asyncio.run(frames.draw_one(job(), projects.load(proj["id"]), 2, 5))
        ok(seen[-1]["refs"] is None, "nothing named: Krea 2 from the words, as before")
    finally:
        pt.undo()


def video_prompts() -> None:
    print("the scene's video prompt")
    proj = make_project([JACKET])
    plan = proj["plan"]
    s = dict(plan["scenes"][0], start_photo="frame_x.png")
    held = prompts.compose({**plan, "rules_v": 10}, s)
    ok("red leather jacket" not in held, "rules_v 10, a scene from its frame: no clothes in the words (the picture carries them)")
    held = prompts.compose({**plan, "rules_v": 11}, s)
    ok(held.count("red leather jacket") == 1 and "wears the same outfit" in held,
       "rules_v 11, a scene from its frame: the outfit once in the words too (a frame cut at the waist has no shoes to keep)")
    free = prompts.compose(plan, plan["scenes"][1])
    ok(not prompts.held(plan, plan["scenes"][1]) and "red leather jacket" in free, "a scene from the words: the outfit with the jacket")


def run() -> None:
    helpers()
    frames_one()
    frames_limit()
    frames_empty()
    video_prompts()


if __name__ == "__main__":
    run()
    print("FAILED" if failed else "all ok", failed or "")
    sys.exit(1 if failed else 0)
