r"""The canvas pictures' audit fixes without a GPU: a writer's frame with Library
items keeps its own prompt (no automatic outfit), the outfit prompt names only the pieces FLUX.2 Klein is given, a
Russian picture text and a Krea 2 picture with wired references are said, an empty piece slot of an automatic outfit
is not an error, a hero of a deleted actor or with a Russian «English look» is said, the clip writer's pictures take
the home's picture LoRA.

    .venv\Scripts\python.exe tools\test_graph_pics_audit.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401
from app import config, graph, items, projects  # noqa: E402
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


tmp = Path(tempfile.mkdtemp(prefix="test_graph_pics_audit_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()


def png(p, color=(10, 20, 30)):
    Image.new("RGB", (64, 64), color).save(p)
    return p


def item(name, kind, desc):
    a = items.save({"name": name, "kind": kind, "desc_en": desc, "desc_ru": desc})
    items.put_image(a["id"], png(tmp / f"{a['id']}.png", (len(name) * 13 % 255, 40, 90)))
    return a


def node(nid, typ, data):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": 0}, "data": data}


def edge(s, t, h="ref", sh="image"):
    return {"id": f"{s}-{t}-{h}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": h}


proj = projects.create({"name": "pics", "aspect": "9:16"})
pid = proj["id"]
f = projects.folder(pid)
png(f / "hero.png")
png(f / "place.png", (1, 2, 3))
top = item("Футболка", "top", "a white t-shirt")
umb = item("Зонт", "prop", "a red umbrella")


def ctx(g):
    return graph.Ctx(projects.load(pid), g)


print("a writer's frame with Library items keeps its prompt")
frame = "Medium shot: the singer walks along the beach at dusk, in the white t-shirt from the third image."
g = {"rev": 0, "nodes": [node("h", "photo", {"file": "hero.png"}), node("pl", "photo", {"file": "place.png", "title": "Место: пляж"}),
                         node("it", "item", {"item": top["id"]}),
                         node("pc", "picture", {"from": "w1", "scene": 0, "model": "flux2", "seed": 1, "prompt": frame})],
     "edges": [edge("h", "pc"), edge("pl", "pc"), edge("it", "pc")]}
c = ctx(g)
a = graph.evaluate_node(c, "pc")
ok("pc" not in c.auto_outfit and a.text == frame, "no automatic outfit on a writer's frame: its own prompt")
ok(len(a.images) == 3, "all three references go")
g["nodes"][-1]["data"].pop("from")
c = ctx(g)
ok("pc" in c.auto_outfit, "the same picture made by hand: the automatic outfit as before")
g = {"rev": 0, "nodes": [node("pl", "photo", {"file": "place.png", "title": "Место: пляж"}), node("it", "item", {"item": umb["id"]}),
                         node("pc", "picture", {"from": "w1", "model": "flux2", "seed": 1, "prompt": "The empty beach, a red umbrella in the sand."})],
     "edges": [edge("pl", "pc"), edge("it", "pc")]}
a = graph.evaluate_node(ctx(g), "pc")
ok(a.text.startswith("The empty beach"), "an empty place's frame: the place is not «the character»")

print("the outfit prompt names only what FLUX.2 Klein takes")
ns = [node("h", "photo", {"file": "hero.png"})] + [node(f"i{k}", "item", {"item": item(f"T{k}", kind, f"piece {k}")["id"]})
                                                   for k, kind in enumerate(("top", "bottom", "shoes", "hat", "glasses", "bag"))]
ns.append(node("pc", "picture", {"model": "flux2", "seed": 1}))
g = {"rev": 0, "nodes": ns, "edges": [edge(n["id"], "pc") for n in ns[:-1]]}
a = graph.evaluate_node(ctx(g), "pc")
ok(len(a.images) == config.FLUX2_MAX_REFS, f"{config.FLUX2_MAX_REFS} images")
ok("sixth" not in a.text and "seventh" not in a.text and "fifth" in a.text, "the prompt counts only the given images")
ok(a.warn and "(2)" in a.warn, "the two left out are said")

print("a Russian picture text is said")
g = {"rev": 0, "nodes": [node("pc", "picture", {"model": "krea2", "prompt": "девушка у моря", "seed": 1})], "edges": []}
a = graph.evaluate_node(ctx(g), "pc")
ok(a.warn and "русские" in a.warn.lower() or "russian" in (a.warn or "").lower(), "Krea: Russian letters warned")
g = {"rev": 0, "nodes": [node("pr", "prompt", {"text": "без штанов"}), node("pc", "picture", {"model": "flux2", "seed": 1})],
     "edges": [edge("pr", "pc", "text", "text")]}
a = graph.evaluate_node(ctx(g), "pc")
ok(bool(a.warn), "FLUX.2: a wired Russian text warned")
g = {"rev": 0, "nodes": [node("pc", "picture", {"model": "krea2", "prompt": "a woman by the sea", "seed": 1})], "edges": []}
ok(not graph.evaluate_node(ctx(g), "pc").warn, "an English text: no warning")

print("Krea 2 with wired references")
g = {"rev": 0, "nodes": [node("h", "photo", {"file": "hero.png"}), node("pc", "picture", {"model": "krea2", "prompt": "a cat", "seed": 1})],
     "edges": [edge("h", "pc")]}
a = graph.evaluate_node(ctx(g), "pc")
ok(a.warn and "Krea 2" in a.warn, "the unused references are said")

print("an empty slot of an automatic outfit")
g = {"rev": 0, "nodes": [node("h", "photo", {"file": "hero.png"}), node("e", "photo", {"title": "Обувь"}), node("it", "item", {"item": top["id"]}),
                         node("pc", "picture", {"model": "flux2", "seed": 1})],
     "edges": [edge("h", "pc"), edge("e", "pc"), edge("it", "pc")]}
c = ctx(g)
ok(graph.evaluate_node(c, "e").state == "empty", "the empty photo is a slot, not an error")
ok(graph.evaluate_node(c, "pc").state == "todo", "the picture is ready to draw")

print("heroes")
g = {"rev": 0, "nodes": [node("hh", "hero", {"actor": "gone123", "en": "an old look"})], "edges": []}
a = graph.evaluate_node(ctx(g), "hh")
ok(a.state == "ready" and a.warn, "a deleted actor: said")
g = {"rev": 0, "nodes": [node("hh", "hero", {"en": "рыжая девушка"})], "edges": []}
ok(bool(graph.evaluate_node(ctx(g), "hh").warn), "a Russian English look: said")
g = {"rev": 0, "nodes": [node("hh", "hero", {"en": "a red-haired woman"})], "edges": []}
ok(not graph.evaluate_node(ctx(g), "hh").warn, "an English look: nothing")

print("the clip writer's pictures take the home's picture LoRA")
src = (ROOT / "app" / "graph.py").read_text(encoding="utf-8")
ok("home_pl" in src and 'nn["data"]["loras"] = [dict(x) for x in home_pl]' in src, "expand_clip's fill puts the home's picture LoRA once")

print("all ok" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
